#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 resolution;
    vec2 boxSize;
    float cornerRadius;
    float nearOffsetY;
    float nearSoftness;
    float shadowAlpha;
    float singleLayer;
};

float sdRoundedBox(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

float softShadow(vec2 p, vec2 b, float r, float blur) {
    float bs = max(blur, 1.0);
    float t = clamp(1.0 - (sdRoundedBox(p, b, r) + bs * 0.15) / bs, 0.0, 1.0);
    return t * t * (3.0 - 2.0 * t);
}

void main() {
    vec2 halfBox = boxSize * 0.5;
    vec2 p = qt_TexCoord0 * resolution - resolution * 0.5;
    float r = clamp(cornerRadius, 0.0, min(halfBox.x, halfBox.y));

    float nearS = softShadow(p - vec2(0.0, nearOffsetY), halfBox, r, nearSoftness);
    float farS = 0.0;
    if (singleLayer < 0.5)
        farS = softShadow(p - vec2(0.0, nearOffsetY * 1.6), halfBox, r, nearSoftness * 1.5);

    // 玻璃内部挖空，半透明时不发黑
    float outside = smoothstep(-1.0, 1.0, sdRoundedBox(p, halfBox, r));
    float a = clamp((nearS * 0.65 + farS * 0.45) * shadowAlpha, 0.0, 1.0) * outside * qt_Opacity;
    fragColor = vec4(0.0, 0.0, 0.0, a);
}
