#version 440

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec2 resolution;
    float cornerRadius;
    float bevelWidth;
    float refractStrength;
    float dispersion;
    float magnification;
    float lens;
    float tinted;
    float darkMix;
    float lodCenter;
    float lodEdge;
    float frostLod;
    float saturationBoost;
    float brightnessBoost;
    float rimOpacity;
    float frostOpacity;
    float innerShadow;
    float materialize;
    vec2 pointerPos;
    float pointerStrength;
    vec4 tintColor;
    vec4 frostCenterColor;
    vec4 frostEdgeColor;
    vec4 fallbackBgColor;
    vec4 borderColor;
    vec4 highlightColor;
};

layout(binding = 1) uniform sampler2D source;

// 像素空间圆角矩形有向距离场（内部 < 0）
float sdRoundedBox(vec2 p, vec2 b, float r) {
    vec2 q = abs(p) - b + vec2(r);
    return min(max(q.x, q.y), 0.0) + length(max(q, 0.0)) - r;
}

// bezel 高度场：中心平坦、边缘陡峭
float bezelHeight(float t) {
    float u = 1.0 - pow(max(t, 0.0), 0.714);
    return sqrt(max(0.0, 1.0 - u * u));
}

float bezelHeightAt(vec2 p, vec2 b, float r, float bevel) {
    return bezelHeight(clamp(-sdRoundedBox(p, b, r) / bevel, 0.0, 1.0));
}

vec2 sdfGradient(vec2 p, vec2 b, float r) {
    const float eps = 0.75;
    vec2 g = vec2(
        sdRoundedBox(p + vec2(eps, 0.0), b, r) - sdRoundedBox(p - vec2(eps, 0.0), b, r),
        sdRoundedBox(p + vec2(0.0, eps), b, r) - sdRoundedBox(p - vec2(0.0, eps), b, r)
    );
    float len = length(g);
    return len > 1e-4 ? g / len : vec2(0.0);
}

// 越界 UV 回落到背景色而非 clamp，避免边缘文字被拉伸/镜像
vec3 sampleLod(vec2 uv, float lod) {
    float inBounds = step(0.0, uv.x) * step(uv.x, 1.0) * step(0.0, uv.y) * step(uv.y, 1.0);
    vec4 s = textureLod(source, clamp(uv, vec2(0.002), vec2(0.998)), lod);
    vec3 col = clamp(s.rgb + fallbackBgColor.rgb * (1.0 - s.a), 0.0, 1.0);
    return mix(fallbackBgColor.rgb, col, inBounds);
}

// 磨砂：高 LOD 上 9 点圆盘采样，消除单次 mipmap 的块状与清晰透底
vec3 sampleFrost(vec2 uv, float lod, vec2 res) {
    vec2 r = exp2(lod) / res;
    vec3 acc = sampleLod(uv, lod) * 0.2;
    for (int i = 0; i < 8; ++i) {
        float a = float(i) * 0.7853982 + 0.3926991;
        acc += sampleLod(uv + vec2(cos(a), sin(a)) * r, lod) * 0.1;
    }
    return acc;
}

vec3 adjustColor(vec3 col, float sat, float bright) {
    float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
    return clamp(mix(vec3(luma), col, sat) * bright, 0.0, 1.0);
}

void main() {
    vec2 res = max(resolution, vec2(1.0));
    vec2 halfSize = res * 0.5;
    float minHalf = min(halfSize.x, halfSize.y);
    float r = clamp(cornerRadius, 0.0, minHalf);
    vec2 p = (qt_TexCoord0 - 0.5) * res;

    float d = sdRoundedBox(p, halfSize, r);
    float shapeMask = 1.0 - smoothstep(-0.75, 0.75, d);
    if (shapeMask <= 0.001) {
        fragColor = vec4(0.0);
        return;
    }

    float depth = max(-d, 0.0);
    float bevel = clamp(bevelWidth, 2.0, minHalf);
    float t = clamp(depth / bevel, 0.0, 1.0);
    float edge = 1.0 - t;
    float h = bezelHeight(t);
    vec2 grad = sdfGradient(p, halfSize, r);

    float lensAmt = clamp(lens, 0.0, 1.0);
    float frost = 1.0 - lensAmt;

    // 放大沿胶囊轴心线径向展开，权重取平滑 bezel 高度，避免映射折叠出重影
    float magW = h * h * (3.0 - 2.0 * h);
    vec2 axisHalf = max(halfSize - vec2(minHalf), vec2(0.0));
    vec2 local = p - clamp(p, -axisHalf, axisHalf);
    float mag = magnification * lensAmt * materialize;
    vec2 magP = p - local + local / (mag * magW + 1.0);

    // 折射位移上限 0.4×bevel，保证位移映射单调不折叠
    float refr = min(refractStrength, bevel * 0.4) * lensAmt * materialize * pow(edge, 1.6);
    vec2 base = magP - grad * refr;

    float lod = mix(lodCenter, lodEdge, pow(edge, 1.3));

    float disp = dispersion * 0.35 * lensAmt * materialize;
    vec2 shift = grad * refr;
    vec3 bg = vec3(0.0);
    if (lensAmt > 0.001) {
        bg = vec3(
            sampleLod((base - shift * disp) / res + 0.5, lod).r,
            sampleLod(base / res + 0.5, lod).g,
            sampleLod((base + shift * disp) / res + 0.5, lod).b
        );
    }
    if (frost > 0.001)
        bg = mix(bg, sampleFrost(qt_TexCoord0, frostLod, res), frost);

    bg = adjustColor(bg, mix(1.02, saturationBoost, frost), brightnessBoost);

    // 磨砂色：中心到边缘渐变，按 frost 混入
    float frostDepth = pow(clamp(depth / max(minHalf, 1.0), 0.0, 1.0), 1.6);
    vec3 frostCol = mix(frostEdgeColor.rgb, frostCenterColor.rgb, frostDepth);
    vec3 col = mix(bg, frostCol, frost * frostOpacity);

    // Clear / Tinted：预乘色值 source-over
    float clearFactor = (1.0 - tinted) * frost;
    float tintK = mix(1.0, 0.18, max(clearFactor, (1.0 - tinted) * lensAmt));
    col = col * (1.0 - tintColor.a * tintK) + tintColor.rgb * tintK;

    // 光照：右侧主光 + 左侧补光 + 底部，指针轻微偏转光向
    vec2 pShift = (pointerPos - 0.5) * pointerStrength * 0.45;
    vec2 n2 = grad;
    float rightKey = pow(max(dot(n2, normalize(vec2(1.0, -0.15) + pShift)), 0.0), 1.6) * 0.85;
    float leftFill = pow(max(dot(n2, normalize(vec2(-1.0, -0.1) + pShift * 0.5)), 0.0), 1.9) * 0.52;
    float bottomRim = pow(max(dot(n2, vec2(0.0, 1.0)), 0.0), 2.1) * 0.22;

    float rimBand = (1.0 - smoothstep(0.0, 2.4, depth)) * rimOpacity * materialize;
    float wideBand = (1.0 - smoothstep(0.0, bevel * 0.42, depth)) * rimOpacity * materialize;

    // 冷色远侧反光与暖色底部焦散
    vec3 coolRefl = vec3(0.12, 0.58, 1.10) * leftFill * wideBand * mix(0.07, 0.10, darkMix);
    vec3 warmCaustic = vec3(1.10, 0.78, 0.48) * bottomRim * wideBand * mix(0.07, 0.09, darkMix);
    col += (coolRefl + warmCaustic) * (0.4 + 0.6 * max(frost, lensAmt * 0.6));

    // 菲涅尔：越靠近 bezel 外缘越强
    float fresnel = pow(edge, 6.0) * 0.02 * materialize;
    float topGlint = (1.0 - smoothstep(0.0, 1.6, depth)) * max(-grad.y, 0.0) * mix(0.28, 0.18, darkMix);
    float spec = clamp(
        (rightKey * 0.72 + leftFill * 0.45 + bottomRim * 0.28) * rimBand + topGlint * rimOpacity + fresnel * 12.0,
        0.0, 1.0);
    if (pointerStrength > 0.001) {
        float maxDim = max(res.x, res.y);
        float pd = length((qt_TexCoord0 - pointerPos) * (res / maxDim));
        spec = clamp(spec + exp(-pd * pd * 14.0) * (0.08 + 0.45 * rimBand) * pointerStrength * materialize, 0.0, 1.0);
    }
    col = col * (1.0 - spec * highlightColor.a) + highlightColor.rgb * spec;

    // 内阴影：上 1.0、左 0.6、右 0.3、下 0.15
    float dirWeight = max(-grad.y, 0.0) + max(-grad.x, 0.0) * 0.6 + max(grad.x, 0.0) * 0.3 + max(grad.y, 0.0) * 0.15;
    float s = (1.0 - smoothstep(0.0, 2.6, depth)) * 0.45
            + (1.0 - smoothstep(0.0, 8.0, depth)) * 0.35
            + (1.0 - smoothstep(0.0, 16.0, depth)) * 0.20;
    col *= 1.0 - s * clamp(dirWeight, 0.0, 1.0) * innerShadow * materialize * mix(0.40, 1.0, darkMix);

    float stroke = 1.0 - smoothstep(0.0, 1.1, depth);
    col = col * (1.0 - stroke * borderColor.a) + borderColor.rgb * stroke;

    float a = shapeMask * qt_Opacity;
    fragColor = vec4(clamp(col, 0.0, 1.0) * a, a);
}
