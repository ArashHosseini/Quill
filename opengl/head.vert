#version 430 core
layout(std430, binding=3) readonly buffer Positions { vec4 posed[]; };
layout(std430, binding=4) readonly buffer Offsets { int offsets[]; };
layout(std430, binding=5) readonly buffer Corners { ivec2 neighbors[]; };
layout(std430, binding=7) readonly buffer BindPositions { vec4 neutral[]; };
layout(std430,binding=8) readonly buffer History { vec4 previous[]; };
uniform mat4 projection_view, previous_clip;
uniform vec2 resolution, sample_offset;
uniform sampler2D skin_height;
uniform sampler2D wr_raise,wr_frown,wr_squint,wr_smile;
uniform vec4 activation[2];
uniform float wrinkle_gain;
out vec4 current_screen, previous_screen;
uniform mat4 model_view;
uniform mat4 light_clip;
in vec4 color;
uniform vec3 skin_tone;
in vec4 material;
in vec2 scan_uvs;
in vec3 regions;
out vec3 anatomy;
out vec3 rest_position;
out vec2 captured_uv;
in float ambient_visibility;
out float cavity_light;
out float compression;
out vec3 albedo;
out vec3 normal;
out vec3 position;
out vec4 surface;
out vec4 shadow_position;
void main() {
    int v = gl_VertexID;
    vec3 p = posed[v].xyz;
    vec3 n = vec3(0);
    float bind_area = 0., posed_area = 0.;
    vec3 rest = neutral[v].xyz;
    rest_position=rest;
    anatomy=regions;
    for (int i = offsets[v]; i < offsets[v+1]; ++i) {
        ivec2 edge = neighbors[i];
        vec3 face_normal = cross(posed[edge.x].xyz-p, posed[edge.y].xyz-p);
        n += face_normal;
        posed_area += length(face_normal);
        bind_area += length(cross(neutral[edge.x].xyz-rest, neutral[edge.y].xyz-rest));
    }
    float relief=(textureLod(skin_height,material.xy,1.).r-.5)*material.z*.00036;
    compression = clamp((bind_area-posed_area)/max(bind_area,1e-10), -.30, .30);
    if(material.z>.1){
        vec2 st=(material.xy-vec2(.25,.10))*2.;
        vec4 weights=mix(activation[0],activation[1],smoothstep(.475,.525,material.x));
        vec4 depths=vec4(textureLod(wr_raise,st,3.).b,textureLod(wr_frown,st,3.).b,
                         textureLod(wr_squint,st,3.).b,textureLod(wr_smile,st,3.).b);
        relief-=min(.00045,.00048*dot(depths,weights)*wrinkle_gain*(1.+compression));
    }
    vec3 offset=normalize(n)*relief;
    p+=offset;
    normal = mat3(model_view) * normalize(n);
    position = (model_view * vec4(p,1)).xyz;
    shadow_position = light_clip * vec4(p,1);
    albedo = color.rgb * mix(vec3(1.),skin_tone,color.a);
    surface = material;
    captured_uv = scan_uvs;
    cavity_light = ambient_visibility;
    current_screen=projection_view*vec4(p,1);
    previous_screen=previous_clip*vec4(previous[v].xyz+offset,1);
    gl_Position=current_screen;
    gl_Position.xy-=2.*sample_offset/resolution*gl_Position.w;
}
