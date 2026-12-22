#version 430 core
layout(std430,binding=3) readonly buffer Positions {vec4 posed[];};
layout(std430,binding=8) readonly buffer History {vec4 previous[];};
in vec4 ids;
in vec3 style;
uniform mat4 clip,old_clip;
uniform mat3 camera;
uniform vec3 centers[2];
uniform vec2 resolution,sample_offset;
out vec3 wetNormal;
out vec2 motion,profile;
void main(){
    ivec4 j=ivec4(ids);
    bool next=(gl_VertexID%2)==1;
    int id=next?j.z:j.y;
    vec3 p=posed[id].xyz;
    vec3 t=normalize(next ? posed[j.w].xyz-posed[j.y].xyz : posed[j.z].xyz-posed[j.x].xyz);
    vec3 radial=normalize(p-centers[int(style.x)]);
    vec3 inward=normalize(cross(radial,t));
    float a=float(gl_VertexID/2)*.4-1.;
    vec3 offset=(.62+a)*style.y*inward+(.000105+.00014*a*a)*radial;
    wetNormal=camera*normalize(radial-1.42*a*inward);
    profile=vec2(a,style.z);
    vec4 now=clip*vec4(p+offset,1.),old=old_clip*vec4(previous[id].xyz+offset,1.);
    motion=.5*resolution*(old.xy/old.w-now.xy/now.w);
    gl_Position=now;
    gl_Position.xy-=2.*sample_offset/resolution*now.w;
}
