cbuffer Params : register(b0, space3)
{
    float4 _87_u_size : packoffset(c0);
    float4 _87_u_canvas : packoffset(c1);
};

Texture2D<float4> u_src : register(t0, space2);
SamplerState _u_src_sampler : register(s0, space2);

static float4 gl_FragCoord;
static float2 v_texCoord;
static float4 o_color;

struct SPIRV_Cross_Input
{
    float2 v_texCoord : TEXCOORD0;
    float4 gl_FragCoord : SV_Position;
};

struct SPIRV_Cross_Output
{
    float4 o_color : SV_Target0;
};

float mod(float x, float y)
{
    return x - y * floor(x / y);
}

float2 mod(float2 x, float2 y)
{
    return x - y * floor(x / y);
}

float3 mod(float3 x, float3 y)
{
    return x - y * floor(x / y);
}

float4 mod(float4 x, float4 y)
{
    return x - y * floor(x / y);
}

float2 curve(inout float2 uv)
{
    uv = (uv * 2.0f) - 1.0f.xx;
    float2 off = abs(uv.yx) / float2(10.0f, 8.0f);
    uv += ((uv * off) * off);
    return (uv * 0.5f) + 0.5f.xx;
}

void frag_main()
{
    float2 param = v_texCoord;
    float2 _46 = curve(param);
    float2 uv = _46;
    bool _54 = uv.x < 0.0f;
    bool _62;
    if (!_54)
    {
        _62 = uv.y < 0.0f;
    }
    else
    {
        _62 = _54;
    }
    bool _69;
    if (!_62)
    {
        _69 = uv.x > 1.0f;
    }
    else
    {
        _69 = _62;
    }
    bool _76;
    if (!_69)
    {
        _76 = uv.y > 1.0f;
    }
    else
    {
        _76 = _69;
    }
    if (_76)
    {
        o_color = float4(0.0f, 0.0f, 0.0f, 1.0f);
        return;
    }
    float2 px = (1.0f.xx / _87_u_canvas.xy) * 0.180000007152557373046875f;
    float3 c = u_src.Sample(_u_src_sampler, uv).xyz * 0.36000001430511474609375f;
    c += ((u_src.Sample(_u_src_sampler, uv + float2(px.x, 0.0f)).xyz + u_src.Sample(_u_src_sampler, uv - float2(px.x, 0.0f)).xyz) * 0.1599999964237213134765625f);
    c += ((u_src.Sample(_u_src_sampler, uv + float2(0.0f, px.y)).xyz + u_src.Sample(_u_src_sampler, uv - float2(0.0f, px.y)).xyz) * 0.1599999964237213134765625f);
    float3 g = 0.0f.xxx;
    for (int k = 0; k < 8; k++)
    {
        float a = float(k) * 0.785399973392486572265625f;
        g += u_src.Sample(_u_src_sampler, uv + ((float2(cos(a), sin(a)) * px) * 4.0f)).xyz;
    }
    g /= 8.0f.xxx;
    c += (max(g - 0.5f.xxx, 0.0f.xxx) * 0.550000011920928955078125f);
    float f = frac(uv.y * _87_u_canvas.y);
    float scan = 0.800000011920928955078125f + (0.20000000298023223876953125f * sin(f * 3.141590118408203125f));
    c *= lerp(1.0f, scan, 0.85000002384185791015625f);
    float m = mod(gl_FragCoord.x, 3.0f);
    float3 mask = 0.980000019073486328125f.xxx;
    if (m < 1.0f)
    {
        mask.x = 1.019999980926513671875f;
    }
    else
    {
        if (m < 2.0f)
        {
            mask.y = 1.019999980926513671875f;
        }
        else
        {
            mask.z = 1.019999980926513671875f;
        }
    }
    c *= mask;
    float2 v = uv * (1.0f.xx - uv.yx);
    c *= pow(clamp((v.x * v.y) * 16.0f, 0.0f, 1.0f), 0.25f);
    c = pow(clamp(c * 1.10000002384185791015625f, 0.0f.xxx, 1.0f.xxx), 0.949999988079071044921875f.xxx);
    o_color = float4(c, 1.0f);
}

SPIRV_Cross_Output main(SPIRV_Cross_Input stage_input)
{
    gl_FragCoord = stage_input.gl_FragCoord;
    gl_FragCoord.w = 1.0 / gl_FragCoord.w;
    v_texCoord = stage_input.v_texCoord;
    frag_main();
    SPIRV_Cross_Output stage_output;
    stage_output.o_color = o_color;
    return stage_output;
}
