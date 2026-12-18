#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 resolution;
    float cornerRadius;
    float bezelWidth;
    float refractStrength;
    float dispersion;
    float materialize;
    float saturationBoost;
    float brightnessBoost;
    float rimOpacity;
    vec2 pointerPos;
    float pointerStrength;
    vec4 tintColor;
    vec4 fallbackBgColor;
    vec4 borderColor;
    vec4 highlightColor;
};

layout(binding = 1) uniform sampler2D source;

// 像素空间圆角矩形有向距离场（内部 < 0，边界 = 0，外部 > 0）
float sdRoundedBox(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

// 数值梯度求 SDF 外法线，保证圆角拐角处平滑无折痕
vec2 calcNormal(vec2 p, vec2 b, float r) {
    const float eps = 0.75;
    float dx = sdRoundedBox(p + vec2(eps, 0.0), b, r) - sdRoundedBox(p - vec2(eps, 0.0), b, r);
    float dy = sdRoundedBox(p + vec2(0.0, eps), b, r) - sdRoundedBox(p - vec2(0.0, eps), b, r);
    vec2 g = vec2(dx, dy);
    float len = length(g);
    return len > 1e-4 ? (g / len) : vec2(0.0);
}

// Qt6 纹理为预乘 alpha，将透明背景区域无缝合成到窗口底色上避免发黑
vec3 sampleOverFallback(vec2 uv) {
    vec4 s = texture(source, uv);
    return clamp(s.rgb + fallbackBgColor.rgb * (1.0 - s.a), 0.0, 1.0);
}

vec3 adjustColor(vec3 col, float sat, float bright) {
    float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
    vec3 saturated = mix(vec3(luma), col, sat);
    return clamp(saturated * bright, 0.0, 1.0);
}

void main() {
    vec2 res = max(resolution, vec2(1.0));
    vec2 halfSize = res * 0.5;
    float r = clamp(cornerRadius, 0.0, min(halfSize.x, halfSize.y));
    vec2 p = (qt_TexCoord0 - 0.5) * res;

    float d = sdRoundedBox(p, halfSize, r);
    float shapeMask = 1.0 - smoothstep(-0.75, 0.75, d);
    if (shapeMask <= 0.001) {
        fragColor = vec4(0.0);
        return;
    }

    // 边缘曲面折射带：越靠近外缘弯曲越强，中心区域平滑归零以保证文字可读
    float edgeDepth = max(-d, 0.0);
    float effBezel = clamp(bezelWidth, 1.0, min(halfSize.x, halfSize.y));
    float t = 1.0 - smoothstep(0.0, effBezel, edgeDepth);
    float curve = t * t * (3.0 - 2.0 * t);

    vec2 normal = calcNormal(p, halfSize, r);
    float effRefract = refractStrength * materialize * curve;
    vec2 offsetUV = (-normal * effRefract) / res;

    // 边缘微弱色散：RGB 三通道按不同折射率采样
    float disp = dispersion * curve * materialize;
    vec2 uvR = clamp(qt_TexCoord0 + offsetUV * (1.0 + disp), vec2(0.001), vec2(0.999));
    vec2 uvG = clamp(qt_TexCoord0 + offsetUV, vec2(0.001), vec2(0.999));
    vec2 uvB = clamp(qt_TexCoord0 + offsetUV * (1.0 - disp), vec2(0.001), vec2(0.999));

    vec3 bg = vec3(
        sampleOverFallback(uvR).r,
        sampleOverFallback(uvG).g,
        sampleOverFallback(uvB).b
    );

    bg = adjustColor(bg, saturationBoost, brightnessBoost);

    // Qt6 ShaderEffect 传入的 color uniform 均为预乘 alpha，直接做 source-over 合成避免二次乘 alpha 发灰
    vec3 glassCol = bg * (1.0 - tintColor.a) + tintColor.rgb;

    // 环绕镜面高光（Specular Rim）：上方主光源 + 底部微弱二次反射
    float rimBand = 1.0 - smoothstep(0.0, 2.4, edgeDepth);
    vec2 lightDir = normalize(vec2(-0.32, -0.95));
    float topSpec = pow(max(dot(normal, lightDir), 0.0), 1.4);
    float bottomBounce = pow(max(dot(normal, -lightDir), 0.0), 2.2) * 0.40;
    float specWeight = clamp((topSpec + bottomBounce) * rimBand * rimOpacity * materialize, 0.0, 1.0);

    // 可开关的指针实时局部镜面高光追踪（按面板最大边归一化保持圆形光斑）
    if (pointerStrength > 0.001) {
        float maxDim = max(res.x, res.y);
        vec2 aspectScale = res / maxDim;
        float dist = length((qt_TexCoord0 - pointerPos) * aspectScale);
        float glint = exp(-dist * dist * 12.0);
        float pointerSpec = glint * (0.14 + 0.56 * rimBand) * pointerStrength * materialize;
        specWeight = clamp(specWeight + pointerSpec, 0.0, 1.0);
    }

    glassCol = glassCol * (1.0 - specWeight * highlightColor.a) + highlightColor.rgb * specWeight;

    // 极细玻璃边缘描边（增强浅色底上的轮廓层次）
    float strokeBand = 1.0 - smoothstep(0.0, 1.1, edgeDepth);
    glassCol = glassCol * (1.0 - strokeBand * borderColor.a) + borderColor.rgb * strokeBand;

    float finalAlpha = shapeMask * qt_Opacity;
    fragColor = vec4(clamp(glassCol, 0.0, 1.0) * finalAlpha, finalAlpha);
}
