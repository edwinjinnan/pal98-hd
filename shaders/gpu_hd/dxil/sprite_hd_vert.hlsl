cbuffer Target : register(b0, space1)
{
    float2 _35_u_targetSize : packoffset(c0);
    float _35_u_scale : packoffset(c0.z);
    float _35_u_unused : packoffset(c0.w);
    float2 _35_u_offset : packoffset(c1);
};


static float4 gl_Position;
static int gl_VertexIndex;
static uint2 a_pad;
static uint2 a_size;
static int2 a_dst;
static float2 v_src;
static uint2 a_src;
static float2 v_hd;
static uint2 a_hd;
static float2 v_fill;
static uint2 a_fill;
static uint4 v_params;
static uint4 a_params;

struct SPIRV_Cross_Input
{
    int2 a_dst : TEXCOORD0;
    uint2 a_size : TEXCOORD1;
    uint2 a_src : TEXCOORD2;
    uint4 a_params : TEXCOORD3;
    uint2 a_hd : TEXCOORD4;
    uint2 a_pad : TEXCOORD5;
    uint2 a_fill : TEXCOORD6;
    uint gl_VertexIndex : SV_VertexID;
};

struct SPIRV_Cross_Output
{
    float2 v_src : TEXCOORD0;
    nointerpolation uint4 v_params : TEXCOORD1;
    float2 v_hd : TEXCOORD2;
    float2 v_fill : TEXCOORD3;
    float4 gl_Position : SV_Position;
};

void vert_main()
{
    float2 corner = float2(float(gl_VertexIndex & 1), float((gl_VertexIndex >> 1) & 1));
    float2 pad = float2(a_pad);
    float2 span = (float2(a_size) * _35_u_scale) + (pad * 2.0f);
    float2 pos = (((float2(a_dst) * _35_u_scale) - pad) + (corner * span)) + _35_u_offset;
    v_src = float2(a_src) + (corner * float2(a_size));
    v_hd = float2(a_hd) + (corner * span);
    v_fill = float2(a_fill) + (corner * span);
    v_params = a_params;
    gl_Position = float4(((pos.x / _35_u_targetSize.x) * 2.0f) - 1.0f, 1.0f - ((pos.y / _35_u_targetSize.y) * 2.0f), 0.0f, 1.0f);
}

SPIRV_Cross_Output main(SPIRV_Cross_Input stage_input)
{
    gl_VertexIndex = int(stage_input.gl_VertexIndex);
    a_pad = stage_input.a_pad;
    a_size = stage_input.a_size;
    a_dst = stage_input.a_dst;
    a_src = stage_input.a_src;
    a_hd = stage_input.a_hd;
    a_fill = stage_input.a_fill;
    a_params = stage_input.a_params;
    vert_main();
    SPIRV_Cross_Output stage_output;
    stage_output.gl_Position = gl_Position;
    stage_output.v_src = v_src;
    stage_output.v_hd = v_hd;
    stage_output.v_fill = v_fill;
    stage_output.v_params = v_params;
    return stage_output;
}
