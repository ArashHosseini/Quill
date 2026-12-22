#version 430 core
in vec2 uv;
uniform sampler2D base, shine, zbuffer;
uniform int inspect_map;
layout(location=0) out vec4 hdr;
layout(location=1) out float depth;
float metres(float z){return .08/(4.-3.98*z);}
void main(){
    depth=texture(zbuffer,uv).r;
    if(inspect_map>0){ hdr=vec4(texture(base,uv).rgb,1); return; }
    if(depth>=1.){
        vec2 d=(uv-vec2(.31,.61))*vec2(1.05,.93);
        hdr=vec4(mix(vec3(.012,.017,.024),vec3(.065,.086,.102),exp(-5.*dot(d,d))),1);
        return;
    }
    vec4 c=texture(base,uv);
    vec3 light=c.rgb;
    vec4 spec=texture(shine,uv);
    if(c.a>.02){
        // Surface, shallow and deep diffusion profiles. Keep specular light sharp.
        float z=metres(depth);
        vec2 delta=(.46+1.6*spec.a)*vec2(float(textureSize(base,0).y)/textureSize(base,0).x,1.)/(.592*z);
        vec3 total=c.rgb, weights=vec3(1.);
        for(int i=0;i<20;i++){
            float r=(float(i)+.5)/20.;
            float mm=.085+4.1*r*r;
            float a=float(i)*2.39996323;
            vec2 sampleUV=uv+vec2(cos(a),sin(a))*mm*.001*delta;
            vec4 s=texture(base,sampleUV);
            float dz=abs(metres(texture(zbuffer,sampleUV).r)-z);
            float tissue=texture(shine,sampleUV).a;
            float continuity=1.-smoothstep(.16,.42,abs(tissue-spec.a));
            vec3 w=s.a*continuity*(1.-smoothstep(.0005,.0014+mm*.0013,dz))*
                   (vec3(.34,.48,.42)*exp(-mm*mm/.11)+vec3(.34,.212,.11)*exp(-mm*mm/.88)
                    +vec3(.31,.045,.013)*exp(-mm*mm/6.7));
            total+=w*s.rgb;
            weights+=w;
        }
        light=mix(light,total/weights,c.a*vec3(1.,.71,.49));
    }
    if(spec.a<-.5){
        float scale=1./(.592*metres(depth));
        // Contact shadow cast by the animated upper eyelid onto the globe.
        float cover=0.;
        for(int i=1;i<=5;i++){
            vec2 tap=uv+vec2(0.,.00068*scale*float(i));
            float lid=texture(shine,tap).a;
            cover+=step(.015,lid)*(1.-smoothstep(.002,.011,abs(metres(depth)-metres(texture(zbuffer,tap).r))));
        }
        light*=1.-.103*cover;
        spec.rgb*=1.-.076*cover;
    }
    hdr=vec4(light+spec.rgb,1);
}
