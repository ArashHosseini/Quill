#version 430 core
uniform sampler2D hdr, zbuffer;
uniform float focus, aperture;
uniform float exposure;
uniform vec2 screen;
uniform int inspect_map;
in vec2 uv;
out vec4 fragment;
float metres(vec2 p){return .08/(4.-3.98*texture(zbuffer,p).r);}
void main(){
    if(inspect_map>0){fragment=vec4(texture(hdr,uv).rgb,1.);return;}
    float z=metres(uv);
    vec2 px=1./screen;
    vec2 d=.26*max(vec2(0.),px-.74/vec2(textureSize(hdr,0)));
    vec3 c=.25*(texture(hdr,uv+d).rgb+texture(hdr,uv-d).rgb+
               texture(hdr,uv+vec2(-d.x,d.y)).rgb+texture(hdr,uv+vec2(d.x,-d.y)).rgb);
    float radius=min(10.,aperture*screen.y*.022*abs(1.-focus/z));
    if(radius>.45 && z<3.99){
        float weight=1.;
        for(int i=1;i<=16;i++){
            float a=i*2.39996323;
            vec2 p=uv+px*vec2(cos(a),sin(a))*radius*sqrt(float(i)/16.);
            float w=1.-smoothstep(.001,.028,z-metres(p));
            c+=w*texture(hdr,p).rgb;
            weight+=w;
        }
        c/=weight;
    }
    c=max(vec3(0.),c*exp2(exposure)*(1.025-.46*dot(uv-.5,uv-.5)));
    // Filmic shoulder and sRGB display transfer.
    float luma=dot(c,vec3(.213,.715,.072));
    c=mix(vec3(luma),c,.86-.24*smoothstep(.72,3.,luma));
    c=(c*(2.51*c+.03))/(c*(2.43*c+.59)+.14);
    c=mix(12.92*c,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
    fragment=vec4(c,1);
}
