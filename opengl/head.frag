#version 430 core
in vec3 albedo;
in vec3 normal;
in vec3 position;
in vec3 anatomy,rest_position;
uniform sampler2D studio;
uniform vec3 sh[9],hair_color;
uniform float environment,studio_angle;
vec3 studioDir(vec3 d){
    float c=cos(studio_angle),s=sin(studio_angle);
    return vec3(c*d.x+s*d.z,d.y,-s*d.x+c*d.z);
}
vec3 irradiance(vec3 n){
    vec3 d=studioDir(n);
    return max(vec3(0.),sh[0]+sh[1]*d.x+sh[2]*d.y+sh[3]*d.z+sh[4]*d.x*d.y+
        sh[5]*d.y*d.z+sh[6]*d.z*d.x+sh[7]*(d.x*d.x-d.y*d.y)+sh[8]*(3.*d.z*d.z-1.));
}
vec3 radiance(vec3 r,float lod){
    vec3 d=studioDir(r);
    vec2 st=vec2(atan(d.x,d.z)*.15915494,.0-asin(clamp(d.y,-1.,1.))*.31830989)+.5;
    return textureLod(studio,st,lod).rgb*environment;
}
in vec4 surface;
in float cavity_light;
in float compression;
in vec4 shadow_position;
uniform sampler2D skin_color;
uniform sampler2D skin_normal;
uniform sampler2D skin_orm, skin_sss;
uniform sampler2D skin_variation;
in vec2 captured_uv;
uniform sampler2D tojek_color, tojek_normal;
uniform int scan_index;
uniform vec3 skin_tone;
uniform vec4 iris_tint, pattern, complexion;
uniform sampler2D wr_raise, wr_frown, wr_squint, wr_smile, iris_map;
uniform vec4 activation[2];
uniform vec4 optical[2];
uniform mat3 eye_basis[2];
uniform int inspect_map;
uniform float wrinkle_gain, scatter_gain, softness, fill_level, rim_level, warmth;
uniform vec3 key;
uniform sampler2D skin_height;
uniform sampler2DShadow shadow_map;
uniform sampler2D ray_lighting;
uniform bool use_ray_lighting;
uniform vec3 eye_centers[2];
in vec4 current_screen,previous_screen;
uniform vec2 resolution, sample_offset;
uniform mat4 model_view;
layout(location=0) out vec4 fragment;
layout(location=1) out vec4 shine;
// Full-size motion is bound to RG16F. The preview pass uses this slot for RGB ORM.
layout(location=2) out vec4 velocity;
layout(location=3) out vec4 diffuse_albedo;
layout(location=4) out vec4 specular_albedo;
layout(location=5) out vec4 normals;


float visibility(vec3 n) {
    vec3 p = shadow_position.xyz / shadow_position.w * .5 + .5;
    float bias = .00020 + .0009 * (1.-max(0.,dot(n,key)));
    float light = 0.;
    for(int x=-2;x<=2;x++) for(int y=-2;y<=2;y++)
        light += texture(shadow_map,vec3(p.xy+vec2(x,y)*.0042*softness,p.z-bias));
    return light / 25.;
}
vec3 faceNormal(vec3 n,vec2 uv,vec3 map) {
    vec3 dx=dFdx(position),dy=dFdy(position);
    vec2 ux=dFdx(uv),uy=dFdy(uv);
    vec3 t=cross(dy,n)*ux.x+cross(n,dx)*uy.x;
    vec3 b=cross(dy,n)*ux.y+cross(n,dx)*uy.y;
    float inv=inversesqrt(max(max(dot(t,t),dot(b,b)),1e-25));
    return normalize(n*map.z+inv*(map.x*t-map.y*b));
}
vec3 unpackFold(sampler2D source,vec2 uv) {
    vec3 m=texture(source,uv).rgb;
    return vec3(2.*(m.xy-128./255.),m.z);
}
vec3 wrinkle(vec2 uv) {
    vec4 activeWeights=mix(activation[0],activation[1],smoothstep(.475,.525,uv.x));
    vec2 chart=(uv-vec2(.25,.10))*2.;
    vec3 map=activeWeights.x*unpackFold(wr_raise,chart)
            +activeWeights.y*unpackFold(wr_frown,chart)
            +activeWeights.z*unpackFold(wr_squint,chart)
            +activeWeights.w*unpackFold(wr_smile,chart);
    return map*wrinkle_gain*clamp(1.+compression*1.65,.6,1.35);
}

// Fit a spherical cap to the posed corneal apex. The inner eye mesh supplies
// visibility through the actual lid aperture, including near-total closure.
void eyeMaterial(vec3 v,out vec3 n,out vec3 pigment,out vec3 irisLight,out float irisMask) {
    int side=surface.w>0.?0:1;
    mat3 frame=eye_basis[side];
    vec4 sizes=optical[side];
    vec3 p=transpose(frame)*(position-eye_centers[side]);
    vec3 viewRay=transpose(frame)*v;
    float radius=sizes.z*.493;
    vec3 origin=vec3(0.,0.,sizes.z-radius);
    vec3 d=p-origin;
    float axial=dot(d,viewRay);
    float t=sqrt(max(0.,axial*axial-dot(d,d)+radius*radius))-axial;
    vec3 hit=p+max(0.,t)*viewRay;
    vec3 cornea=normalize(hit-origin);
    vec3 transmit=refract(-viewRay,cornea,1./1.376);
    float travel=max(0.,hit.z-sizes.w)/max(.15,-transmit.z);
    vec2 xy=(hit.xy+transmit.xy*travel)/sizes.y;
    float r=length(xy);
    float blend=smoothstep(.86,1.23,r);
    n=frame*normalize(mix(cornea,normalize(p),blend));
    float pupil=clamp(sizes.x/sizes.y,.035,.94);
    float irisCoord=.456+.544*(r-pupil)/max(.06,1.-pupil);
    vec2 irisUV=.5+.485*xy*(irisCoord/max(.001,r));
    if(pattern.z>0.){
        float a=iris_tint.w+float(side)*1.76;
        irisUV=.5+mat2(cos(a),sin(a),-sin(a),cos(a))*(irisUV-.5);
    }
    vec3 iris=texture(iris_map,irisUV).rgb;
    float value=dot(iris,vec3(.27,.58,.15));
    if(pattern.z>0.){
        // Retain the baked radial fibers, warm collarette and dark outer ring.
        float inner=smoothstep(-.025,.135,iris.r-iris.g);
        iris=iris_tint.rgb*(value/.38)*mix(vec3(1.),vec3(1.19,.96,.72),inner);
    }else{
        iris=mix(vec3(value),iris,.68)*(.67+.08*smoothstep(.57,.87,r));
    }
    float edge=max(.009,fwidth(r));
    iris*=mix(vec3(1.),vec3(.53,.61,.64),smoothstep(.83,1.,r));
    iris*=mix(vec3(.085),vec3(1.),smoothstep(pupil-edge,pupil+edge+.035,r));
    irisMask=(1.-smoothstep(.95,1.02,r))*smoothstep(.0,.32,viewRay.z);
    vec2 uv=p.xy/sizes.y;
    float veins=sin(uv.y*24.+3.*sin(uv.x*4.+uv.y*6.)+.63*sin(uv.x*26.+uv.y*5.));
    float vessel=(1.-smoothstep(.03,.21,abs(veins)))*smoothstep(1.02,2.25,length(uv));
    vec3 white=mix(vec3(.78,.764,.743),vec3(.66,.394,.372),.66*smoothstep(1.07,2.34,length(uv)));
    white*=mix(vec3(.79,.86,.92),vec3(1.),smoothstep(.97,1.19,r));
    white*=1.-vessel*vec3(.05,.17,.13);
    pigment=mix(white,iris,irisMask);
    // Light entering at the opposite limbus lights the recessed iris.
    vec3 k=transpose(frame)*key;
    float caustic=smoothstep(-.7,.88,dot(-xy,k.xy));
    irisLight=vec3(.48+.62*max(k.z,0.)+caustic*.55);
}

float panel(vec3 r,vec3 axis,vec2 extent){
    vec3 x=normalize(cross(vec3(0,1,0),axis)),y=cross(axis,x);
    float facing=dot(r,axis);
    vec2 p=abs(vec2(dot(r,x),dot(r,y)))/max(.01,facing);
    vec2 coverage=1.-smoothstep(extent*.62,extent,p);
    return coverage.x*coverage.y*step(.0,facing);
}
float skin_reflection(vec3 n,vec3 v,vec3 l,float roughness) {
    float nv=max(dot(n,v),.001), nl=max(dot(n,l),0.);
    vec3 h=normalize(v+l);
    float nh=max(dot(n,h),0.), vh=max(dot(v,h),0.);
    float a2=pow(roughness,4.);
    float d=a2/(3.14159*pow(nh*nh*(a2-1.)+1.,2.));
    float vis=.5/max(.001,nl*sqrt(nv*nv*(1.-a2)+a2)+nv*sqrt(nl*nl*(1.-a2)+a2));
    return nl*d*vis*(.028+.972*pow(clamp(1.-vh,0.,1.),5.));
}
// The capture atlases contain eyelid gaps, hair and mouth interiors. Blend
// only registered skin into the shared high-resolution rig material.
void capturedSkin(vec2 uv,vec3 detail,inout vec3 pigment,inout vec3 tangentMap){
    vec2 st=captured_uv;
    vec2 face=vec2(abs(uv.x-.5),uv.y);
    float coverage=smoothstep(.072,.148,uv.y)*(1.-smoothstep(.148,.202,face.x));
    float socket=length((face-vec2(.079,.282))/vec2(.063,.039));
    float mouth=length((face-vec2(0.,.468))/vec2(.071,.033));
    float nostril=length((face-vec2(.028,.409))/vec2(.035,.032));
    coverage*=smoothstep(.83,1.30,socket)*smoothstep(.92,1.53,mouth)*smoothstep(.68,1.23,nostril);
    if(scan_index==2){
        // A warm, freckled variation of the base skin. Two scales of noise
        // stay attached to the UV chart through deformation and playback.
        vec4 fine=texture(skin_variation,uv*2.7+vec2(.17,.61));
        vec4 broad=texture(skin_variation,uv*.91+vec2(.32,.08));
        vec2 cheek=(face-vec2(.092,.36))/vec2(.104,.062);
        float mask=coverage*(.23+.77*exp(-dot(cheek,cheek)));
        float spots=clamp(1.7*fine.g+.58*broad.g,0.,1.)*mask;
        float warmth=mask*(.46+.54*broad.r);
        pigment*=vec3(1.01,.944,.865)+vec3(.11,.005,-.015)*warmth;
        pigment*=1.-vec3(.34,.51,.55)*spots;
        tangentMap.xy+=(fine.ba-.5)*.10*coverage;
        return;
    }
    vec3 signal;
    coverage*=1.-smoothstep(.536,.63,uv.y);
    float hairline=abs(st.x-.5)+.78*max(0.,st.y-.64);
    coverage*=1.-smoothstep(.226,.289,hairline);
    float lips=length((st*1024.-vec2(512.,426.))/vec2(122.,66.));
    coverage*=smoothstep(.91,1.22,lips);
    signal=texture(tojek_color,st).rgb*vec3(1.28,1.27,1.24);
    // The GLB atlas runs in the opposite vertical direction. Drop the
    // low-frequency normals already supplied by the posed GNM mesh.
    vec2 slope=texture(tojek_normal,st).xy-textureLod(tojek_normal,st,3.8).xy;
    tangentMap.xy+=slope*vec2(1.,-1.)*coverage;
    // Keep fine pore contrast beyond the resolution of the color captures.
    pigment=mix(pigment,signal+.81*detail,.90*coverage);
}
void main() {
    vec3 geometric=normalize(normal), n=geometric, v=normalize(-position);
    vec3 color=albedo;
    float skin=clamp(surface.z,0.,1.);
    bool eye=abs(surface.w)>.5;
    float lip=0.,rough=.54,irisMask=0.;
    vec3 irisLight=vec3(0.);
    vec3 orm=vec3(1.,.54,0.),sss=vec3(0.),fold=vec3(0.),tangentMap=vec3(0.,0.,1.);
    bool oral=anatomy.y>.5;
    vec3 pigment=vec3(0.);
    if(skin>.001){
        vec2 uv=clamp(surface.xy,vec2(.012),vec2(.988,.855));
        vec3 scan=texture(skin_color,uv).rgb;
        vec3 detail=clamp(scan-texture(skin_color,uv,2.).rgb,vec3(-.05),vec3(.05));
        pigment=scan+.48*detail;
        vec2 mouth=(uv-vec2(.5,.47))/vec2(.059,.017);
        lip=(1.-smoothstep(.72,1.13,length(mouth)))*smoothstep(.12,.29,pigment.r-pigment.g);
        lip=max(lip,anatomy.z*smoothstep(.10,.29,pigment.r-pigment.g));
        orm=texture(skin_orm,uv).rgb;
        sss=texture(skin_sss,uv).rgb;
        fold=wrinkle(uv);
        tangentMap=texture(skin_normal,uv).rgb*2.-1.;
        if(scan_index!=0) capturedSkin(uv,detail,pigment,tangentMap);
        if(pattern.z>0.){
            // Only rest-space UVs enter the noise lookup, including during speech.
            vec4 patchData=texture(skin_variation,uv*pattern.z+pattern.xy);
            vec2 face=vec2(abs(uv.x-.5),uv.y);
            float lids=1.-smoothstep(.78,1.4,length((face-vec2(.079,.296))/vec2(.055,.027)));
            float skinMask=(1.-lids)*(1.-lip);
            float cheek=1.-smoothstep(.3,1.25,length((face-vec2(.103,.367))/vec2(.102,.079)));
            float bridge=1.-smoothstep(.2,1.2,length((face-vec2(.0,.36))/vec2(.072,.048)));
            float flush=max(cheek,bridge);
            float beard=smoothstep(.414,.475,uv.y-.18*face.x)*(1.-smoothstep(.55,.64,uv.y));
            float smoothBeard=beard*clamp(1.-complexion.w,0.,1.)*skinMask;
            vec3 soft=textureLod(skin_color,uv,4.7).rgb;
            // Suppress repeated scan blemishes while retaining facial landmarks.
            float marks=smoothstep(.06,.16,length(soft-scan))*skinMask
                       *smoothstep(.055,.078,face.x)*smoothstep(.315,.35,uv.y);
            pigment=mix(pigment,soft,max(.88*smoothBeard,.93*marks));
            pigment*=mix(skin_tone,pow(skin_tone,vec3(.77,.85,.82)),lip);
            float variation=patchData.r-.5;
            pigment*=1.+skinMask*(variation*vec3(.102,.16,.18)
                       +flush*complexion.z*vec3(.40,-.66,-.75));
            float spot=pattern.w*patchData.g*(.19+.81*flush)*skinMask;
            pigment*=1.-spot*vec3(.32,.44,.49);
            tangentMap.xy*=mix(1.,complexion.x,skinMask)*(1.-.44*smoothBeard);
            tangentMap.xy+=(patchData.ba-.5)*(.39*complexion.x*skinMask);
            orm.g=clamp(orm.g+skinMask*(complexion.y+.085*variation),.27,.72);
        }
        // A second pore scale in the undeformed atlas, with localized oil breakup.
        vec4 fine=texture(skin_variation,uv*8.+pattern.yx);
        float poreZone=skin*(1.-lip)*(.35+.65*smoothstep(.04,.18,abs(uv.x-.5)));
        tangentMap.xy+=(fine.ba-.5)*.24*poreZone;
        orm.g=clamp(orm.g+.08*(fine.r-.5)*poreZone,.25,.72);
        // Carry the groom pigment through the scanned brow roots.
        if(hair_color.r>0.){
            vec2 brow=vec2(abs(uv.x-.5),uv.y);
            float band=.257+.026*smoothstep(.094,.14,brow.x);
            float root=(1.-smoothstep(.013,.029,abs(uv.y-band)))*
                       smoothstep(.015,.033,brow.x)*(1.-smoothstep(.116,.153,brow.x));
            root*=1.-smoothstep(.24,.57,scan.g);
            pigment=mix(pigment,sqrt(hair_color*.052)*(.66+scan.g),.55*root);
        }
        color=mix(color,pigment,skin);
        tangentMap.xy*=.96+.93*compression;
        tangentMap.xy+=fold.xy*.72;
        tangentMap=normalize(tangentMap);
        n=faceNormal(geometric,uv,normalize(mix(vec3(0,0,1),tangentMap,skin)));
        color*=mix(vec3(1.),vec3(.93,1.025,1.03),lip);
        color*=1.-vec3(.126,.172,.18)*fold.z;
        rough=clamp(mix(orm.g,.289,lip)+fold.z*.078,.245,.72);
    }
    if(inspect_map<0){
        // All six thumbnails use one rasterization of the deformed surface.
        // Keep the attachment order aligned with the material view selector.
        vec4 blank=vec4(.035,.035,.035,1.);
        fragment=skin>.1 ? vec4(pigment,1.) : blank;
        shine=skin>.1 ? vec4(tangentMap*.5+.5,1.) : blank;
        velocity=skin>.1 ? vec4(orm,1.) : blank;
        diffuse_albedo=skin>.1 ? vec4(sss,1.) : blank;
        // Keep fine creases legible after downsampling the preview.
        specular_albedo=skin>.1 ? vec4(sqrt(vec3(fold.z,length(fold.xy),.0144*fold.z)),1.) : blank;
        normals=skin>.1 ? vec4(texture(skin_height,surface.xy).rrr,1.) : blank;
        return;
    }
    if(oral){
        vec2 uv=rest_position.xy*34.+rest_position.z*vec2(4.,11.);
        vec4 bumps=texture(skin_variation,uv);
        if(anatomy.y<1.5){
            float enamel=.5+.5*sin(uv.y*46.+.9*sin(uv.x*53.));
            color=vec3(.89,.844,.744)+.025*enamel;
            rough=.235;
        }else if(anatomy.y<3.5){
            bool tongue=anatomy.y>2.5;
            vec3 tint=tongue?vec3(.62,.292,.292):vec3(.609,.257,.244);
            color=tint+vec3(.09,.085,.064)*(bumps.r-.5);
            vec2 slope=(bumps.ba-.5)*(tongue?.58:.18);
            n=faceNormal(n,uv,vec3(slope,1.));
            rough=tongue?.32:.265;
        }
    }
    if(eye){
        eyeMaterial(v,n,color,irisLight,irisMask);
        rough=.105;
    }
    float ao=mix(.26,1.,smoothstep(.10,.99,cavity_light));
    if(!gl_FrontFacing && !eye) color *= .48;
    vec4 traced=vec4(1.,1.,0.,0.);
    if(use_ray_lighting){
        vec2 uv=(gl_FragCoord.xy+sample_offset)/resolution;
        traced=texture(ray_lighting,uv);
        // Keep contact edges sharp while filtering the stochastic disk samples.
        vec4 sum=traced;
        float weight=1.;
        for(int i=0;i<8;i++){
            float a=float(i)*.785398;
            vec2 d=vec2(cos(a),sin(a))*1.28/vec2(textureSize(ray_lighting,0));
            vec4 s=texture(ray_lighting,uv+d);
            float w=.69*(1.-smoothstep(.2,.72,abs(s.x-traced.x)+abs(s.y-traced.y)));
            sum+=s*w;
            weight+=w;
        }
        traced=sum/weight;
    }
    float shadow=use_ray_lighting ? traced.x : visibility(geometric);
    if(use_ray_lighting) ao=mix(.08,1.,pow(traced.y,1.65));
    // Keep baked micro-occlusion separate from broad ray visibility.
    ao*=mix(1.,orm.r,.33*skin);
    float nl=dot(n,key);
    float wrap=mix(.018,.073,skin)+.19*softness;
    float diffuse=max(0.,(nl+wrap)/(1.+wrap));
    float opposite=1.-2.*smoothstep(-.30,.30,key.x);
    vec3 fill=normalize(vec3(opposite*.73,.22,.71));
    vec3 rim=normalize(vec3(opposite*.79,.39,-.56));
    float edge=max(0.,dot(n,rim));
    vec3 sky=mix(vec3(.074,.05,.044),vec3(.14,.166,.212),clamp(.5+.5*n.y,0.,1.));
    vec3 directColor=mix(vec3(.94,.965,1.02),vec3(1.15,.83,.49),warmth);
    vec3 fillColor=fill_level*vec3(.079,.095,.134);
    vec3 studioLight=irradiance(n)*environment;
    vec3 illumination=ao*(sky*(.16+.19*fill_level)+.68*fillColor*max(0.,dot(n,fill))
                           +studioLight*(.033+.047*fill_level));
    illumination+=directColor*diffuse*mix(.022,1.,shadow);
    illumination+=rim_level*ao*vec3(.51,.68,.92)*edge;
    illumination+=traced.b*vec3(.48,.225,.143);
    float scatter=clamp(skin*sss.r*scatter_gain,0.,1.);
    if(oral && anatomy.y<3.5){
        bool enamel=anatomy.y<1.5;
        scatter=(enamel?.26:.48)*scatter_gain;
        sss.g=enamel?.20:.42;
        illumination*=.58+.42*ao;
        illumination+=traced.a*(enamel?vec3(.37,.33,.23):vec3(.46,.13,.084));
    }
    illumination+=scatter*vec3(.145,.044,.019)*smoothstep(-.65,.24,nl)*(1.-shadow*.77);
    illumination+=scatter*sss.b*traced.a*vec3(1.55,.29,.135);
    float nv=clamp(dot(n,v),0.,1.);
    float fresnel=pow(1.-nv,5.);
    vec3 reflected=vec3(0.);
    if(eye){
        vec3 reflectRay=reflect(-v,n);
        float keyPanel=panel(reflectRay,normalize(key+vec3(.14,-.045,.22)),vec2(.64,.62)*softness);
        float fillPanel=panel(reflectRay,fill,vec2(.105,.128));
        float window=panel(reflectRay,normalize(vec3(.07,.46,.88)),vec2(.55,.093));
        // The rougher conjunctiva softens the reflected panels outside the limbus.
        float film=mix(.16,1.,irisMask);
        vec3 room=radiance(reflectRay,mix(4.0,1.65,irisMask));
        reflected=(.022+.978*fresnel)*(sky+film*(directColor*keyPanel*28.*(.45+.55*shadow)
                    +room*.92+fillColor*fillPanel*12.+vec3(.85,.91,1.)*window*.78));
        illumination=mix(illumination*.80,irisLight*(.42+.58*shadow),irisMask)*(.59+.41*ao);
    }else if(skin>.001 && gl_FrontFacing){
        float effective=pow(pow(rough,4.)+softness*softness*.083,.25);
        float oil=mix(skin_reflection(n,v,key,.60),skin_reflection(n,v,key,effective),.72);
        reflected=directColor*oil*shadow*(.89+lip*.4);
        reflected+=fillColor*skin_reflection(n,v,fill,max(.38,rough));
        reflected+=rim_level*vec3(.43,.50,.61)*skin_reflection(n,v,rim,max(.46,rough));
        reflected+=sky*(.021+.29*fresnel)*(.6+fill_level*.4);
        reflected+=radiance(reflect(-v,n),3.7+rough*7.)*(.004+.028*fresnel)*(.8+lip);
        reflected*=skin*mix(.19,1.,ao);
    }else if(oral && anatomy.y<3.5){
        float wet=anatomy.y<1.5?.6:1.;
        reflected=directColor*skin_reflection(n,v,key,max(rough,.32))*shadow*ao;
        reflected+=radiance(reflect(-v,n),2.5+rough*3.)*(.018+.12*fresnel)*wet*ao*ao;
    }
    float scalp=(hair_color.r>0. && !eye && !oral) ? smoothstep(-4.,13.,anatomy.x) : 0.;
    if(scalp>0.){
        scatter*=1.-scalp;
        color=mix(color,sqrt(.014*hair_color),scalp);
        reflected*=1.-.94*scalp;
        rough=mix(rough,.68,scalp);
    }
    color=clamp(color,.002,1.);
    vec3 linear=mix(color/12.92,pow((color+.055)/1.055,vec3(2.4)),step(.04045,color));
    diffuse_albedo=vec4(linear*(1.-orm.b),1.);
    specular_albedo=vec4(mix(mix(vec3(eye?.022:.028),linear,orm.b),vec3(1.),fresnel),1.);
    normals=vec4(transpose(mat3(model_view))*n,rough);
    velocity=vec4(.5*resolution*(previous_screen.xy/previous_screen.w-current_screen.xy/current_screen.w),0.,0.);
    fragment=vec4(diffuse_albedo.rgb*illumination,scatter);
    shine=vec4(reflected,eye?-1.:sss.g);
    if(inspect_map>0){
        vec3 debug=inspect_map==1 ? pigment : inspect_map==2 ? tangentMap*.5+.5 :
                   inspect_map==3 ? orm : inspect_map==4 ? sss : inspect_map==6 ? texture(skin_height,surface.xy).rrr :
                   vec3(fold.z,length(fold.xy),.12*fold.z);
        fragment=vec4(skin>.1 ? debug : vec3(.035),0.);
        shine=vec4(0.);
    }
}
