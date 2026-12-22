#version 430 core
uniform vec3 key;
in vec3 wetNormal;
in vec2 motion,profile;
layout(location=0) out vec4 hdr;
layout(location=1) out vec4 velocity;
void main(){
    vec3 n=normalize(wetNormal);
    float h=max(0.,dot(n,normalize(vec3(0,0,1)+key)));
    float a=(1.-smoothstep(.48,1.,abs(profile.x)))*(.33+.32*profile.y);
    vec3 wet=mix(vec3(.24,.13,.106),vec3(.39,.112,.087),profile.y);
    hdr=vec4(wet+vec3(2.2,2.1,1.96)*pow(h,165.)+.19*pow(h,25.),a);
    velocity=vec4(motion,0.,a);
}
