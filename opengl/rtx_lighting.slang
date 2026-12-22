// Lighting for the same opaque triangles and perspective camera as the OpenGL pass.
RaytracingAccelerationStructure scene;
StructuredBuffer<float4> positions;
StructuredBuffer<uint> indices;
RWTexture2D<unorm float4> lighting;
RWTexture2D<float4> history;
uint passIndex, samples, progressive;
uint2 size;
float softness;
float3 camera, forward, right, up, key;

StructuredBuffer<uint> offsets;
StructuredBuffer<uint2> neighbors;
StructuredBuffer<float4> normals;
RWStructuredBuffer<float4> outputNormals;
uint vertexCount;

[shader("compute")]
[numthreads(128,1,1)]
void smoothNormals(uint3 tid : SV_DispatchThreadID)
{
    uint v=tid.x;
    if(v>=vertexCount) return;
    float3 n=0, p=positions[v].xyz;
    for(uint i=offsets[v];i<offsets[v+1];i++) {
        uint2 edge=neighbors[i];
        n+=cross(positions[edge.x].xyz-p,positions[edge.y].xyz-p);
    }
    outputNormals[v]=float4(n*rsqrt(max(dot(n,n),1.e-25)),0);
}

void tangentFrame(float3 n, out float3 t, out float3 b)
{
    t = normalize(cross(abs(n.y) < .9 ? float3(0,1,0) : float3(1,0,0), n));
    b = cross(n,t);
}

[shader("compute")]
[numthreads(8,8,1)]
void traceLighting(uint3 tid : SV_DispatchThreadID)
{
    if (any(tid.xy >= size)) return;
    float2 uv = (float2(tid.xy) + .5) / float2(size) * 2 - 1;
    float3 dir = normalize(forward + uv.x*right + uv.y*up);
    float z = dot(dir, forward);
    RayDesc primary = {camera, .02/z, dir, 4./z};
    RayQuery<RAY_FLAG_FORCE_OPAQUE> hit;
    hit.TraceRayInline(scene, RAY_FLAG_NONE, 255, primary);
    while (hit.Proceed()) {}
    if (hit.CommittedStatus() != COMMITTED_TRIANGLE_HIT) {
        lighting[tid.xy] = float4(1,1,0,0);
        return;
    }

    uint face = 3 * hit.CommittedPrimitiveIndex();
    float3 a = positions[indices[face]].xyz;
    float3 n = normalize(cross(positions[indices[face+1]].xyz-a, positions[indices[face+2]].xyz-a));
    if (dot(n,dir) > 0) n = -n;
    float3 p = camera + dir*hit.CommittedRayT() + .00008*n;
    float3 kt,kb,t,b;
    tangentFrame(key,kt,kb);
    float2 bc=hit.CommittedTriangleBarycentrics();
    float3 smoothNormal=normals[indices[face]].xyz*(1-bc.x-bc.y)
                       +normals[indices[face+1]].xyz*bc.x+normals[indices[face+2]].xyz*bc.y;
    if(dot(smoothNormal,n)>.6) n=normalize(smoothNormal);
    tangentFrame(n,t,b);
    float sun = 0, ambient = 0, indirect = 0, incident = 0;
    // Rotate the area-light sequence per pixel to prevent stepped penumbrae.
    float phase = 6.2831853*frac(52.982*frac(dot(float2(tid.xy),float2(.06711056,.00583715))));
    phase += float(passIndex)*2.39996323;
    for (uint i = 0; i < samples; ++i) {
        float shift=progressive!=0 ? frac(.5+float(passIndex)*.75487766) : .5;
        float r = sqrt((i+shift)/samples);
        float angle = 2.39996323*i+phase;
        float2 disk = r*float2(cos(angle),sin(angle));
        RayDesc shadow = {p, .00004, normalize(key+softness*(kt*disk.x+kb*disk.y)), .8};
        RayQuery<RAY_FLAG_FORCE_OPAQUE | RAY_FLAG_ACCEPT_FIRST_HIT_AND_END_SEARCH> occluder;
        occluder.TraceRayInline(scene, RAY_FLAG_NONE, 255, shadow);
        while (occluder.Proceed()) {}
        // Cosine and solid-angle weighting across the disk. Use a small floor
        // to retain a visibility estimate for transmission near the terminator.
        float weight=max(.025,dot(n,shadow.Direction))*pow(saturate(dot(key,shadow.Direction)),3.);
        incident+=weight;
        sun += occluder.CommittedStatus() == COMMITTED_NOTHING ? weight : 0;

        // Decouple the diffuse path from the sampled point on the emitter.
        float phi = 2.39996323*i - phase;
        float2 hemi = r*float2(cos(phi),sin(phi));
        RayDesc local = {p, .00004, t*hemi.x+b*hemi.y+n*sqrt(1-r*r), progressive!=0?.19:.038};
        RayQuery<RAY_FLAG_FORCE_OPAQUE> cavity;
        cavity.TraceRayInline(scene, RAY_FLAG_NONE, 255, local);
        while (cavity.Proceed()) {}
        ambient += cavity.CommittedStatus() == COMMITTED_TRIANGLE_HIT ?
                   smoothstep(0., .028, cavity.CommittedRayT()) : 1.;
        // Cosine-weighted diffuse path with one extra surface and a visibility ray to the key.
        if (cavity.CommittedStatus() == COMMITTED_TRIANGLE_HIT) {
            uint other = 3 * cavity.CommittedPrimitiveIndex();
            float3 q = positions[indices[other]].xyz;
            float3 m = normalize(cross(positions[indices[other+1]].xyz-q,positions[indices[other+2]].xyz-q));
            if (dot(m,local.Direction)>0) m=-m;
            float3 at = p+local.Direction*cavity.CommittedRayT()+.00008*m;
            RayDesc bounce = {at, .00004, shadow.Direction, .8};
            occluder.TraceRayInline(scene, RAY_FLAG_NONE, 255, bounce);
            while (occluder.Proceed()) {}
            if (occluder.CommittedStatus()==COMMITTED_NOTHING)
                indirect+=saturate(dot(m,shadow.Direction));
            if(progressive!=0) {
                // A second cosine-weighted segment and a connection to the disk.
                float3 u,w;
                tangentFrame(m,u,w);
                float f=frac(.37+float(i)*.618034+passIndex*.414214);
                float theta=phi*1.392+2.49;
                RayDesc extra={at,.00006,m*sqrt(1-f)+sqrt(f)*(u*cos(theta)+w*sin(theta)),.18};
                RayQuery<RAY_FLAG_FORCE_OPAQUE> secondary;
                secondary.TraceRayInline(scene,RAY_FLAG_NONE,255,extra);
                while(secondary.Proceed()) {}
                if(secondary.CommittedStatus()==COMMITTED_TRIANGLE_HIT) {
                    uint j=3*secondary.CommittedPrimitiveIndex();
                    float3 q2=positions[indices[j]].xyz;
                    float3 n2=normalize(cross(positions[indices[j+1]].xyz-q2,positions[indices[j+2]].xyz-q2));
                    if(dot(n2,extra.Direction)>0) n2=-n2;
                    bounce.Origin=at+extra.Direction*secondary.CommittedRayT()+.00008*n2;
                    occluder.TraceRayInline(scene,RAY_FLAG_NONE,255,bounce);
                    while(occluder.Proceed()) {}
                    if(occluder.CommittedStatus()==COMMITTED_NOTHING)
                        indirect+=.32*saturate(dot(n2,shadow.Direction));
                }
            }
        }
    }
    // Backlit thin surfaces transmit red light. Measure thickness toward the source.
    float through=0;
    if(dot(n,key)<0) {
        RayDesc inside={p-.00016*n,.00003,key,.014};
        RayQuery<RAY_FLAG_FORCE_OPAQUE> exitRay;
        exitRay.TraceRayInline(scene,RAY_FLAG_NONE,255,inside);
        while(exitRay.Proceed()) {}
        if(exitRay.CommittedStatus()==COMMITTED_TRIANGLE_HIT)
            through=exp(-exitRay.CommittedRayT()*300.)*saturate(-dot(n,key));
    }
    float4 value=float4(sun/incident, ambient/samples, indirect/samples, through);
    if(progressive!=0){
        if(passIndex>0)
            value=lerp(history[tid.xy],value,1./float(passIndex+1));
        history[tid.xy]=value;
    }
    lighting[tid.xy]=value;
}
