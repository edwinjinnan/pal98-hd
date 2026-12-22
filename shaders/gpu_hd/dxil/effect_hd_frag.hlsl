cbuffer Params : register(b0, space3)
{
    int _26_u_mode : packoffset(c0);
    int _26_u_phase : packoffset(c0.y);
    int _26_u_pitch : packoffset(c0.z);
    int _26_u_shift : packoffset(c0.w);
    int _26_u_from : packoffset(c1);
    int _26_u_to : packoffset(c1.y);
    int _26_u_step : packoffset(c1.z);
    int _26_u_waveIndex : packoffset(c1.w);
    int4 _26_u_wave[8] : packoffset(c2);
    int _26_u_scale : packoffset(c10);
    int _26_u_pad0 : packoffset(c10.y);
    int _26_u_pad1 : packoffset(c10.z);
    int _26_u_pad2 : packoffset(c10.w);
};

Texture2D<float4> u_first : register(t0, space2);
SamplerState _u_first_sampler : register(s0, space2);
Texture2D<float4> u_second : register(t1, space2);
SamplerState _u_second_sampler : register(s1, space2);

static float4 gl_FragCoord;
static float4 o_color;
static float2 v_texCoord;

struct SPIRV_Cross_Input
{
    float2 v_texCoord : TEXCOORD0;
    float4 gl_FragCoord : SV_Position;
};

struct SPIRV_Cross_Output
{
    float4 o_color : SV_Target0;
};

uint2 spvTextureSize(Texture2D<float4> Tex, uint Level, out uint Param)
{
    uint2 ret;
    Tex.GetDimensions(Level, ret.x, ret.y, Param);
    return ret;
}

void frag_main()
{
    int2 pos = int2(gl_FragCoord.xy);
    int2 low = pos / _26_u_scale.xx;
    if (_26_u_mode == 0)
    {
        float4 c = u_first.Load(int3(pos, 0));
        float4 _58;
        if (c.w < 0.5f)
        {
            _58 = 0.0f.xxxx;
        }
        else
        {
            _58 = float4(clamp(c.xyz + (float(_26_u_shift) / 15.0f).xxx, 0.0f.xxx, 1.0f.xxx), 1.0f);
        }
        o_color = _58;
    }
    else
    {
        if (_26_u_mode == 1)
        {
            float fy = ((float(pos.y) + 0.5f) / float(_26_u_scale)) - 0.5f;
            int r0 = int(floor(fy));
            float t = fy - float(r0);
            uint _115_dummy_parameter;
            int rows = int2(spvTextureSize(u_first, uint(0), _115_dummy_parameter)).y / _26_u_scale;
            int a = (_26_u_waveIndex + (((r0 % rows) + rows) % rows)) % 32;
            int b = (a + 1) % 32;
            float offset = lerp(float(_26_u_wave[a / 4][a % 4]), float(_26_u_wave[b / 4][b % 4]), t);
            uint _160_dummy_parameter;
            int w = int2(spvTextureSize(u_first, uint(0), _160_dummy_parameter)).x;
            int x = (((pos.x + int(round(offset * float(_26_u_scale)))) % w) + w) % w;
            o_color = u_first.Load(int3(int2(x, pos.y), 0));
        }
        else
        {
            if ((((low.y * _26_u_pitch) + low.x) % 6) != _26_u_phase)
            {
                discard;
            }
            o_color = u_first.Load(int3(pos, 0));
        }
    }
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
