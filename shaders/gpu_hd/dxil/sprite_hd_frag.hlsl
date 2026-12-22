Texture2D<float4> u_atlas : register(t0, space2);
SamplerState _u_atlas_sampler : register(s0, space2);
Texture2D<float4> u_hdScreen : register(t2, space2);
SamplerState _u_hdScreen_sampler : register(s2, space2);
Texture2D<float4> u_chunks : register(t4, space2);
SamplerState _u_chunks_sampler : register(s4, space2);
Texture2D<float4> u_hdAtlas : register(t1, space2);
SamplerState _u_hdAtlas_sampler : register(s1, space2);
Texture2D<float4> u_palette : register(t3, space2);
SamplerState _u_palette_sampler : register(s3, space2);

static float4 gl_FragCoord;
static uint4 v_params;
static float4 o_color;
static float2 v_src;
static float2 v_hd;
static float2 v_fill;

struct SPIRV_Cross_Input
{
    float2 v_src : TEXCOORD0;
    nointerpolation uint4 v_params : TEXCOORD1;
    float2 v_hd : TEXCOORD2;
    float2 v_fill : TEXCOORD3;
    float4 gl_FragCoord : SV_Position;
};

struct SPIRV_Cross_Output
{
    float4 o_color : SV_Target0;
};

void frag_main()
{
    uint mode = v_params.x;
    int shift = int(v_params.y) - 128;
    int color = int(v_params.z);
    uint hdKind = v_params.w & 15u;
    bool hasChunk = (v_params.w & 16u) != 0u;
    bool hasFill = (v_params.w & 32u) != 0u;
    bool hasHD = hdKind != 0u;
    if (mode == 5u)
    {
        o_color = 0.0f.xxxx;
        return;
    }
    if (!hasHD)
    {
        float4 texel = u_atlas.Load(int3(int2(v_src), 0));
        if (texel.y < 0.5f)
        {
            discard;
        }
        if (mode == 4u)
        {
            float4 below = u_hdScreen.Load(int3(int2(gl_FragCoord.xy), 0));
            if (below.w < 0.5f)
            {
                discard;
            }
            o_color = float4(below.xyz * 0.5f, below.w);
            return;
        }
        o_color = 0.0f.xxxx;
        return;
    }
    float4 t;
    if (hdKind == 2u)
    {
        if (u_atlas.Load(int3(int2(v_src), 0)).y < 0.5f)
        {
            discard;
        }
        float4 _142;
        if (hasChunk)
        {
            _142 = u_chunks.Load(int3(int2(v_hd), 0));
        }
        else
        {
            _142 = 0.0f.xxxx;
        }
        t = _142;
        if ((t.w < 0.5f) && hasFill)
        {
            t = u_hdAtlas.Load(int3(int2(v_fill), 0));
        }
        if (t.w < 0.5f)
        {
            o_color = 0.0f.xxxx;
            return;
        }
    }
    else
    {
        t = u_hdAtlas.Load(int3(int2(v_hd), 0));
        if (hdKind == 3u)
        {
            if (t.w < 0.5f)
            {
                discard;
            }
            o_color = float4(u_palette.Load(int3(int2(color, 0), 0)).xyz, 0.60000002384185791015625f);
            return;
        }
        if (t.w < 0.5f)
        {
            discard;
        }
    }
    float3 rgb = t.xyz;
    if (mode == 4u)
    {
        float4 below_1 = u_hdScreen.Load(int3(int2(gl_FragCoord.xy), 0));
        if (below_1.w < 0.5f)
        {
            discard;
        }
        rgb = below_1.xyz * 0.5f;
        o_color = float4(rgb, below_1.w);
        return;
    }
    else
    {
        if (mode == 1u)
        {
            rgb = clamp(rgb + (float(shift) / 15.0f).xxx, 0.0f.xxx, 1.0f.xxx);
        }
        else
        {
            if (mode == 2u)
            {
                float lum = dot(rgb, float3(0.2989999949932098388671875f, 0.58700001239776611328125f, 0.114000000059604644775390625f));
                int level = clamp(int((lum * 15.0f) + 0.5f) + shift, 0, 15);
                rgb = u_palette.Load(int3(int2((color & 240) | level, 0), 0)).xyz;
            }
        }
    }
    o_color = float4(rgb, (hdKind == 2u) ? 1.0f : 0.800000011920928955078125f);
}

SPIRV_Cross_Output main(SPIRV_Cross_Input stage_input)
{
    gl_FragCoord = stage_input.gl_FragCoord;
    gl_FragCoord.w = 1.0 / gl_FragCoord.w;
    v_params = stage_input.v_params;
    v_src = stage_input.v_src;
    v_hd = stage_input.v_hd;
    v_fill = stage_input.v_fill;
    frag_main();
    SPIRV_Cross_Output stage_output;
    stage_output.o_color = o_color;
    return stage_output;
}
