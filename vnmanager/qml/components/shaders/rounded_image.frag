#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 itemSize;
    vec4 paintedRect;
    float cornerRadius;
};

layout(binding = 1) uniform sampler2D source;

float sdRoundedBox(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

void main() {
    vec2 p = qt_TexCoord0 * itemSize;
    vec2 uv = (p - paintedRect.xy) / max(paintedRect.zw, vec2(1e-3));
    vec4 color = texture(source, clamp(uv, 0.0, 1.0));

    vec2 halfBox = itemSize * 0.5;
    float r = clamp(cornerRadius, 0.0, min(halfBox.x, halfBox.y));
    float d = sdRoundedBox(p - halfBox, halfBox, r);
    float aa = max(fwidth(d), 1e-4);
    float mask = 1.0 - smoothstep(-aa, 0.0, d);

    // 完整显示模式下图片外的留白保持透明
    vec2 inside = step(vec2(-1e-4), uv) * step(uv, vec2(1.0001));
    fragColor = color * (mask * inside.x * inside.y * qt_Opacity);
}
