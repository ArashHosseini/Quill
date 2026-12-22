#version 430 core
layout(local_size_x = 128) in;
struct RestVertex { vec4 position; vec4 weights; };
layout(std430, binding=0) readonly buffer Rest { RestVertex rest[]; };
layout(std430, binding=1) readonly buffer Identity { float identity_basis[]; };
layout(std430, binding=2) readonly buffer ExpressionPose { float expression_pose_basis[]; };
layout(std430, binding=3) writeonly buffer Positions { vec4 posed[]; };
layout(std430, binding=7) writeonly buffer BindPositions { vec4 neutral[]; };
uniform int vertex_count;
layout(std430, binding=6) readonly buffer Coefficients {
    float identity[253];
    float expression_pose[419]; // 383 expressions and 36 rotation-matrix residuals
};
uniform mat4 joints[4];

void main() {
    int v = int(gl_GlobalInvocationID.x);
    if (v >= vertex_count) return;
    vec3 p = rest[v].position.xyz;
    for (int i = 0; i < identity.length(); ++i) {
        if (identity[i] == 0.0) continue;
        int k = 3 * (i * vertex_count + v);
        p += identity[i] * vec3(identity_basis[k], identity_basis[k+1], identity_basis[k+2]);
    }
    neutral[v] = vec4(p,1);
    for (int i = 0; i < expression_pose.length(); ++i) {
        if (expression_pose[i] == 0.0) continue;
        int k = 3 * (i * vertex_count + v);
        p += expression_pose[i] * vec3(expression_pose_basis[k], expression_pose_basis[k+1], expression_pose_basis[k+2]);
    }
    vec3 result = vec3(0);
    for (int j = 0; j < 4; ++j)
        result += rest[v].weights[j] * (joints[j] * vec4(p, 1)).xyz;
    posed[v] = vec4(result, 1);
}
