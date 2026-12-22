#version 430 core
layout(std430,binding=3) readonly buffer Positions {vec4 posed[];};
layout(std430,binding=8) readonly buffer History {vec4 previous[];};
uniform mat4 clip,old_clip;
uniform vec2 resolution,sample_offset;
in vec3 ids,weights,direction,bend;
in vec4 style;
out vec3 detail;
out vec2 motion;
uniform mat3 camera;
uniform vec3 key,hair_color,strand_tint;
out vec3 radiance;
flat out float seed;
vec3 strandAxis,rootNormal;
vec4 strand(bool old,float t,out vec2 tangent){
    ivec3 i=ivec3(ids);
    vec3 a=old?previous[i.x].xyz:posed[i.x].xyz;
    vec3 b=old?previous[i.y].xyz:posed[i.y].xyz;
    vec3 c=old?previous[i.z].xyz:posed[i.z].xyz;
    vec3 root=a*weights.x+b*weights.y+c*weights.z;
    vec3 x=normalize(b-a),z=normalize(cross(x,c-a));
    mat3 frame=mat3(x,cross(z,x),z);
    mat4 m=old?old_clip:clip;
    vec3 dp=frame*(direction+4.*(1.-2.*t)*bend);
    strandAxis=normalize(camera*dp);
    rootNormal=camera*z;
    tangent=(m*vec4(dp,0.)).xy*resolution;
    return m*vec4(root+z*.000043+frame*(t*direction+4.*t*(1.-t)*bend),1.);
}
uniform float stubble;
uniform float segments;
void main(){
    float t=float(gl_VertexID/2)/segments;
    seed=fract(float(gl_InstanceID)*.618034);
    vec2 tangent;
    vec4 old=strand(true,t,tangent);
    vec4 p=strand(false,t,tangent);
    motion=.5*resolution*(old.xy/old.w-p.xy/p.w);
    float radius=style.x*.001*resolution.y/(.592*p.w)*pow(1.-t,.66);
    float side=(gl_VertexID&1)==0?-1.:1.;
    vec2 across=normalize(vec2(-tangent.y,tangent.x)+vec2(.0000001));
    float size=max(.57,radius+.29);
    p.xy+=2.*(side*across*size-sample_offset)/resolution*p.w;
    gl_Position=p;
    float opacity=style.z*(style.w==1.?stubble:1.);
    float light=max(0.,dot(rootNormal,key));
    vec3 H=normalize(key+vec3(0,0,1));
    float spec=dot(strandAxis,H);
    float gleam=exp(-38.*pow(abs(spec+.10),2.))+.54*exp(-12.*spec*spec);
    vec3 dye=style.w>1.5 ? hair_color : strand_tint*vec3(1.,.74,.61);
    if(hair_color.r>0. && style.w<1.5 && style.y<.2)
        dye=mix(dye,hair_color,.32);
    float rim=pow(clamp(1.-rootNormal.z,0.,1.),3.);
    radiance=dye*style.y*(.35+light+rim*.52)*(.5+.8*t);
    radiance+=vec3(.066,.059,.055)*gleam*(.25+light+rim)*(.26+.74*t);
    detail=vec3(side,style.w,opacity*min(1.,radius/.45));
}
