#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 resolution;
    float progress;
    float darkMode;
    vec4 accentColor;
};

layout(binding = 1) uniform sampler2D source;

// 页面 Sweep 折射波前转场（按 Qt6 预乘 alpha 处理）
void main() {
    float p = clamp(progress, 0.0, 1.0);
    float waveCenter = mix(-0.22, 1.22, p);
    float dist = qt_TexCoord0.x - waveCenter;
    float bandWidth = 0.16;
    float band = exp(-(dist * dist) / (2.0 * bandWidth * bandWidth * 0.38));

    float envelope = sin(p * 3.14159265);
    float refractOffset = -sign(dist) * band * 0.022 * envelope;
    vec2 uvR = clamp(qt_TexCoord0 + vec2(refractOffset * 1.35, 0.0), vec2(0.001), vec2(0.999));
    vec2 uvG = clamp(qt_TexCoord0 + vec2(refractOffset, 0.0), vec2(0.001), vec2(0.999));
    vec2 uvB = clamp(qt_TexCoord0 + vec2(refractOffset * 0.65, 0.0), vec2(0.001), vec2(0.999));

    float lod = band * 2.4;
    vec4 sR = textureLod(source, uvR, lod);
    vec4 sG = textureLod(source, uvG, lod);
    vec4 sB = textureLod(source, uvB, lod);
    vec3 col = vec3(sR.r, sG.g, sB.b);
    float srcA = sG.a;

    // 玻璃高光脊线（source-over）
    float ridge = exp(-(dist * dist) / (2.0 * 0.018 * 0.018));
    vec3 glow = mix(vec3(1.0), accentColor.rgb, 0.25);
    float glowAlpha = clamp(ridge * mix(0.28, 0.20, darkMode) * envelope, 0.0, 1.0);
    col = col * (1.0 - glowAlpha) + glow * glowAlpha;

    float outA = clamp(max(srcA, glowAlpha), 0.0, 1.0) * qt_Opacity;
    fragColor = vec4(clamp(col, 0.0, 1.0) * qt_Opacity, outA);
}
