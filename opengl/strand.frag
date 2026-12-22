#version 430 core
in vec3 detail;
in vec2 motion;
in vec3 radiance;
flat in float seed;
layout(location=0) out vec4 hdr;
layout(location=1) out vec4 velocity;
layout(location=2) out vec4 depth;
void main(){
    float alpha=(1.-smoothstep(.42,1.,abs(detail.x)))*detail.z;
    if(detail.y>1.5){
        // Stochastic subpixel coverage lets deeper strands fill gaps instead
        // of retaining the clear color behind the first transparent fragment.
        // Correlate coverage along a fiber so flyaways remain continuous in motion.
        alpha=smoothstep(.90*seed,.90*seed+.14,alpha*1.42);
        if(alpha<.08) discard;
    }else if(alpha<.005) discard;
    hdr=vec4(radiance,alpha);
    velocity=vec4(motion,0.,alpha);
    depth=vec4(gl_FragCoord.z,0.,0.,1.);
}
