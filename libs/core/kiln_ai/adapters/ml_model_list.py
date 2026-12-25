"""Kiln's built-in model list: model families and names, per-provider model configs, and lookup helpers."""

from enum import Enum
from typing import List

from pydantic import BaseModel, Field, model_validator

from kiln_ai.datamodel.datamodel_enums import (
    ChatStrategy,
    KilnMimeType,
    ModelProviderName,
    StructuredOutputMode,
)


class ModelFamily(str, Enum):
    """
    Enumeration of supported model families/architectures.
    """

    gpt = "gpt"
    llama = "llama"
    muse = "muse"
    phi = "phi"
    mistral = "mistral"
    gemma = "gemma"
    gemini = "gemini"
    claude = "claude"
    mixtral = "mixtral"
    qwen = "qwen"
    deepseek = "deepseek"
    dolphin = "dolphin"
    grok = "grok"
    kimi = "kimi"
    hunyuan = "hunyuan"
    glm = "glm"
    ernie = "ernie"
    minimax = "minimax"
    pangu = "pangu"
    bytedance = "bytedance"
    stepfun = "stepfun"
    mimo = "mimo"
    nemotron = "nemotron"
    arcee = "arcee"
    sakana = "sakana"
    thinking_machines = "thinking_machines"
    jev = "jev"
    liquid = "liquid"
    reflection = "reflection"
    elorian = "elorian"
    xingchen = "xingchen"
    ling = "ling"
    inception = "inception"
    prismml = "prismml"
    paper_instruments = "paper_instruments"
    ricursive = "ricursive"
    nex = "nex"
    motif = "motif"
    kt = "kt"
    radixark = "radixark"
    upstage = "upstage"
    amazon = "amazon"
    subquadratic = "subquadratic"


# Where models have instruct and raw versions, instruct is default and raw is specified
class ModelName(str, Enum):
    """
    Enumeration of specific model versions supported by the system.
    Where models have instruct and raw versions, instruct is default and raw is specified.
    """

    fugu_max = "fugu_max"
    fugu_ultra_v2 = "fugu_ultra_v2"
    fugu_ultra = "fugu_ultra"
    muse_wonder_1_0 = "muse_wonder_1_0"
    muse_spark_open = "muse_spark_open"
    muse_spark_1_2 = "muse_spark_1_2"
    muse_spark_1_1 = "muse_spark_1_1"
    muse_ember_1_1 = "muse_ember_1_1"
    muse_ember = "muse_ember"
    muse_glimmer_1_5 = "muse_glimmer_1_5"
    muse_glimmer_30b = "muse_glimmer_30b"
    llama_3_1_8b = "llama_3_1_8b"
    llama_3_1_70b = "llama_3_1_70b"
    llama_3_1_405b = "llama_3_1_405b"
    llama_3_2_1b = "llama_3_2_1b"
    llama_3_2_3b = "llama_3_2_3b"
    llama_3_2_11b = "llama_3_2_11b"
    llama_3_2_90b = "llama_3_2_90b"
    llama_3_3_70b = "llama_3_3_70b"
    llama_4_maverick = "llama_4_maverick"
    llama_4_scout = "llama_4_scout"
    gpt_6_3_astra = "gpt_6_3_astra"
    gpt_6_2_astra_pro = "gpt_6_2_astra_pro"
    gpt_6_2_astra = "gpt_6_2_astra"
    gpt_6_2_sol_pro = "gpt_6_2_sol_pro"
    gpt_6_2_sol = "gpt_6_2_sol"
    gpt_6_1_sol_pro = "gpt_6_1_sol_pro"
    gpt_6_1_sol = "gpt_6_1_sol"
    gpt_6_1_terra_pro = "gpt_6_1_terra_pro"
    gpt_6_1_terra = "gpt_6_1_terra"
    gpt_6_astra = "gpt_6_astra"
    gpt_6_sol_pro = "gpt_6_sol_pro"
    gpt_6_sol = "gpt_6_sol"
    gpt_6_luna_pro = "gpt_6_luna_pro"
    gpt_6_luna = "gpt_6_luna"
    gpt_5_6_sol = "gpt_5_6_sol"
    gpt_5_6_terra = "gpt_5_6_terra"
    gpt_5_6_luna = "gpt_5_6_luna"
    gpt_5_5 = "gpt_5_5"
    gpt_5_4_pro = "gpt_5_4_pro"
    gpt_5_4 = "gpt_5_4"
    gpt_5_4_mini = "gpt_5_4_mini"
    gpt_5_4_nano = "gpt_5_4_nano"
    gpt_5_2_pro = "gpt_5_2_pro"
    gpt_5_2 = "gpt_5_2"
    gpt_5_3_chat = "gpt_5_3_chat"
    gpt_5_2_chat = "gpt_5_2_chat"
    gpt_5 = "gpt_5"
    gpt_5_1 = "gpt_5_1"
    gpt_5_chat = "gpt_5_chat"
    gpt_5_mini = "gpt_5_mini"
    gpt_5_nano = "gpt_5_nano"
    gpt_4o_mini = "gpt_4o_mini"
    gpt_4o = "gpt_4o"
    gpt_4_1 = "gpt_4_1"
    gpt_4_1_mini = "gpt_4_1_mini"
    gpt_4_1_nano = "gpt_4_1_nano"
    gpt_o3_low = "gpt_o3_low"
    gpt_o3_medium = "gpt_o3_medium"
    gpt_o3_high = "gpt_o3_high"
    gpt_oss_20b = "gpt_oss_20b"
    gpt_oss_120b = "gpt_oss_120b"
    gpt_o1_low = "gpt_o1_low"
    gpt_o1_medium = "gpt_o1_medium"
    gpt_o1_high = "gpt_o1_high"
    gpt_o4_mini_low = "gpt_o4_mini_low"
    gpt_o4_mini_medium = "gpt_o4_mini_medium"
    gpt_o4_mini_high = "gpt_o4_mini_high"
    gpt_o3_mini_low = "gpt_o3_mini_low"
    gpt_o3_mini_medium = "gpt_o3_mini_medium"
    gpt_o3_mini_high = "gpt_o3_mini_high"
    phi_3_5 = "phi_3_5"
    phi_4 = "phi_4"
    phi_4_5p6b = "phi_4_5p6b"
    phi_4_mini = "phi_4_mini"
    mistral_5_flash = "mistral_5_flash"
    mistral_5_nano = "mistral_5_nano"
    mistral_large_4 = "mistral_large_4"
    mistral_large = "mistral_large"
    mistral_3_large_2512 = "mistral_3_large_2512"
    mistral_nemo = "mistral_nemo"
    mistral_small_4 = "mistral_small_4"
    mistral_small_3 = "mistral_small_3"
    mistral_medium_3_5 = "mistral_medium_3_5"
    mistral_medium_3_1 = "mistral_medium_3_1"
    mistral_small_creative = (
        "mistral_small_creative"  # mistralai/mistral-small-creative
    )
    ministral_3_14b_2512 = "ministral_3_14b_2512"
    ministral_3_8b_2512 = "ministral_3_8b_2512"
    ministral_3_3b_2512 = "ministral_3_3b_2512"
    magistral_medium = "magistral_medium"
    magistral_medium_thinking = "magistral_medium_thinking"
    gemma_4_31b = "gemma_4_31b"
    gemma_4_27b = "gemma_4_27b"
    gemma_4_e4b = "gemma_4_e4b"
    gemma_4_e2b = "gemma_4_e2b"
    gemma_2_2b = "gemma_2_2b"
    gemma_2_9b = "gemma_2_9b"
    gemma_2_27b = "gemma_2_27b"
    gemma_3_0p27b = "gemma_3_0p27b"
    gemma_3_1b = "gemma_3_1b"
    gemma_3_4b = "gemma_3_4b"
    gemma_3_12b = "gemma_3_12b"
    gemma_3_27b = "gemma_3_27b"
    gemma_3n_2b = "gemma_3n_2b"
    gemma_3n_4b = "gemma_3n_4b"
    claude_fable_5_2 = "claude_fable_5_2"
    claude_fable_5_1 = "claude_fable_5_1"
    claude_fable_5 = "claude_fable_5"
    claude_haiku_5_5 = "claude_haiku_5_5"
    claude_3_5_haiku = "claude_3_5_haiku"
    claude_4_5_haiku = "claude_4_5_haiku"
    claude_3_5_sonnet = "claude_3_5_sonnet"
    claude_3_7_sonnet = "claude_3_7_sonnet"
    claude_3_7_sonnet_thinking = "claude_3_7_sonnet_thinking"
    claude_sonnet_4 = "claude_sonnet_4"
    claude_sonnet_5_6 = "claude_sonnet_5_6"
    claude_sonnet_5_5 = "claude_sonnet_5_5"
    claude_sonnet_5 = "claude_sonnet_5"
    claude_sonnet_4_6 = "claude_sonnet_4_6"
    claude_sonnet_4_5 = "claude_sonnet_4_5"
    claude_opus_4 = "claude_opus_4"
    claude_opus_5_6 = "claude_opus_5_6"
    claude_opus_5_5 = "claude_opus_5_5"
    claude_opus_5 = "claude_opus_5"
    claude_opus_4_1 = "claude_opus_4_1"
    claude_opus_4_5 = "claude_opus_4_5"
    claude_opus_4_6 = "claude_opus_4_6"
    claude_opus_4_7 = "claude_opus_4_7"
    claude_opus_4_8 = "claude_opus_4_8"
    gemini_1_5_flash = "gemini_1_5_flash"
    gemini_1_5_flash_8b = "gemini_1_5_flash_8b"
    gemini_1_5_pro = "gemini_1_5_pro"
    gemini_2_0_flash = "gemini_2_0_flash"
    gemini_2_0_flash_lite = "gemini_2_0_flash_lite"
    gemini_2_5_pro = "gemini_2_5_pro"
    gemini_2_5_flash = "gemini_2_5_flash"
    gemini_2_5_flash_lite = "gemini_2_5_flash_lite"
    gemini_3_5_flash_lite = "gemini_3_5_flash_lite"
    gemini_3_1_flash_lite = "gemini_3_1_flash_lite"
    gemini_3_1_flash_lite_preview = "gemini_3_1_flash_lite_preview"
    gemini_3_1_pro_preview = "gemini_3_1_pro_preview"
    gemini_3_pro_preview = "gemini_3_pro_preview"
    gemini_4_carbon = "gemini_4_carbon"
    gemini_4_argon = "gemini_4_argon"
    gemini_4_neon = "gemini_4_neon"
    gemini_helium = "gemini_helium"
    gemini_4_hydrogen = "gemini_4_hydrogen"
    gemini_3_8_flash = "gemini_3_8_flash"
    gemini_3_7_flash = "gemini_3_7_flash"
    gemini_3_6_flash = "gemini_3_6_flash"
    gemini_3_5_flash = "gemini_3_5_flash"
    gemini_3_flash = "gemini_3_flash"
    nemotron_70b = "nemotron_70b"
    nemotron_3p5_super_vl = "nemotron_3p5_super_vl"
    nemotron_3p5_lightning = "nemotron_3p5_lightning"
    nemotron_3_ultra = "nemotron_3_ultra"
    nemotron_3_super = "nemotron_3_super"
    nemotron_3_nano = "nemotron_3_nano"
    mixtral_8x7b = "mixtral_8x7b"
    qwen_2p5_7b = "qwen_2p5_7b"
    qwen_2p5_14b = "qwen_2p5_14b"
    qwen_2p5_72b = "qwen_2p5_72b"
    qwen_2p5_vl_3b = "qwen_2p5_vl_3b"
    qwen_2p5_vl_7b = "qwen_2p5_vl_7b"
    qwen_2p5_vl_32b = "qwen_2p5_vl_32b"
    qwen_2p5_vl_72b = "qwen_2p5_vl_72b"
    qwq_32b = "qwq_32b"
    deepseek_4_1_flash_1214 = "deepseek_4_1_flash_1214"
    deepseek_4_1_flash_1214_fast = "deepseek_4_1_flash_1214_fast"
    deepseek_4_1_flash_1017 = "deepseek_4_1_flash_1017"
    deepseek_4_1_flash_1017_fast = "deepseek_4_1_flash_1017_fast"
    deepseek_4_1_flash = "deepseek_4_1_flash"
    deepseek_4_pro_0813 = "deepseek_4_pro_0813"
    deepseek_4_pro = "deepseek_4_pro"
    deepseek_4_flash = "deepseek_4_flash"
    deepseek_3_2 = "deepseek_3_2"
    deepseek_3_1 = "deepseek_3_1"
    deepseek_3_1_terminus = "deepseek_3_1_terminus"
    deepseek_3 = "deepseek_3"
    deepseek_r1 = "deepseek_r1"
    deepseek_r1_0528 = "deepseek_r1_0528"
    deepseek_r1_0528_distill_qwen3_8b = "deepseek_r1_0528_distill_qwen3_8b"
    deepseek_r1_distill_qwen_32b = "deepseek_r1_distill_qwen_32b"
    deepseek_r1_distill_llama_70b = "deepseek_r1_distill_llama_70b"
    deepseek_r1_distill_qwen_14b = "deepseek_r1_distill_qwen_14b"
    deepseek_r1_distill_qwen_1p5b = "deepseek_r1_distill_qwen_1p5b"
    deepseek_r1_distill_qwen_7b = "deepseek_r1_distill_qwen_7b"
    deepseek_r1_distill_llama_8b = "deepseek_r1_distill_llama_8b"
    dolphin_2_9_8x22b = "dolphin_2_9_8x22b"
    grok_2 = "grok_2"
    grok_3 = "grok_3"
    grok_3_mini = "grok_3_mini"
    grok_4_7 = "grok_4_7"
    grok_4_5 = "grok_4_5"
    grok_4_3 = "grok_4_3"
    grok_4_20 = "grok_4_20"
    grok_4_1_fast = "grok_4_1_fast"
    grok_4 = "grok_4"
    qwen_3p5_flash = "qwen_3p5_flash"
    qwen_3p5_9b = "qwen_3p5_9b"
    qwen_3p5_4b = "qwen_3p5_4b"
    qwen_3p5_122b_a10b = "qwen_3p5_122b_a10b"
    qwen_3p5_27b = "qwen_3p5_27b"
    qwen_3p5_35b_a3b = "qwen_3p5_35b_a3b"
    qwen_4_max = "qwen_4_max"
    qwen_4_35b_a3b = "qwen_4_35b_a3b"
    qwen_3p8_max_0902 = "qwen_3p8_max_0902"
    qwen_3p8_max = "qwen_3p8_max"
    qwen_3p8_max_prime = "qwen_3p8_max_prime"
    qwen_3p8_2p4t_a95b = "qwen_3p8_2p4t_a95b"
    qwen_3p8_flash = "qwen_3p8_flash"
    qwen_3p8_omni_flash = "qwen_3p8_omni_flash"
    qwen_3p8_27b = "qwen_3p8_27b"
    qwen_3p7_flash = "qwen_3p7_flash"
    qwen_3p7_plus = "qwen_3p7_plus"
    qwen_3p7_max = "qwen_3p7_max"
    qwen_3p6_flash = "qwen_3p6_flash"
    qwen_3p6_35b_a3b = "qwen_3p6_35b_a3b"
    qwen_3p6_27b = "qwen_3p6_27b"
    qwen_3p6_plus = "qwen_3p6_plus"
    qwen_3p5_plus = "qwen_3p5_plus"
    qwen_3p5_397b_a17b = "qwen_3p5_397b_a17b"
    qwen_3_next_80b_a3b = "qwen_3_next_80b_a3b"
    qwen_3_next_80b_a3b_thinking = "qwen_3_next_80b_a3b_thinking"
    qwen_3_max_thinking = "qwen_3_max_thinking"
    qwen_3_max = "qwen_3_max"
    qwen_3_0p6b = "qwen_3_0p6b"
    qwen_3_0p6b_no_thinking = "qwen_3_0p6b_no_thinking"
    qwen_3_1p7b = "qwen_3_1p7b"
    qwen_3_1p7b_no_thinking = "qwen_3_1p7b_no_thinking"
    qwen_3_4b = "qwen_3_4b"
    qwen_3_4b_no_thinking = "qwen_3_4b_no_thinking"
    qwen_3_8b = "qwen_3_8b"
    qwen_3_8b_no_thinking = "qwen_3_8b_no_thinking"
    qwen_3_14b = "qwen_3_14b"
    qwen_3_14b_no_thinking = "qwen_3_14b_no_thinking"
    qwen_3_30b_a3b_2507 = "qwen_3_30b_a3b_2507"
    qwen_3_30b_a3b = "qwen_3_30b_a3b"
    qwen_3_30b_a3b_2507_no_thinking = "qwen_3_30b_a3b_2507_no_thinking"
    qwen_3_30b_a3b_no_thinking = "qwen_3_30b_a3b_no_thinking"
    qwen_3_32b = "qwen_3_32b"
    qwen_3_32b_no_thinking = "qwen_3_32b_no_thinking"
    qwen_3_235b_a22b_2507 = "qwen_3_235b_a22b_2507"
    qwen_3_235b_a22b = "qwen_3_235b_a22b"
    qwen_3_235b_a22b_2507_no_thinking = "qwen_3_235b_a22b_2507_no_thinking"
    qwen_3_235b_a22b_no_thinking = "qwen_3_235b_a22b_no_thinking"
    qwen_3_vl_2b = "qwen_3_vl_2b"
    qwen_3_vl_4b = "qwen_3_vl_4b"
    qwen_3_vl_8b = "qwen_3_vl_8b"
    qwen_3_vl_30b = "qwen_3_vl_30b"
    qwen_3_vl_32b = "qwen_3_vl_32b"
    qwen_3_vl_235b_a22b = "qwen_3_vl_235b_a22b"
    qwen_3_vl_235b_a22b_no_thinking = "qwen_3_vl_235b_a22b_no_thinking"
    qwen_3_vl_32b_no_thinking = "qwen_3_vl_32b_no_thinking"
    qwen_3_vl_30b_a3b_no_thinking = "qwen_3_vl_30b_a3b_no_thinking"
    qwen_3_vl_8b_no_thinking = "qwen_3_vl_8b_no_thinking"
    qwen_long_l1_32b = "qwen_long_l1_32b"
    kimi_k3_1_pro = "kimi_k3_1_pro"
    kimi_k3 = "kimi_k3"
    kimi_k3_fast = "kimi_k3_fast"
    kimi_k2_6 = "kimi_k2_6"
    kimi_k2 = "kimi_k2"
    kimi_k2_0905 = "kimi_k2_0905"
    kimi_k2_thinking = "kimi_k2_thinking"
    kimi_k2_5 = "kimi_k2_5"
    kimi_dev_72b = "kimi_dev_72b"
    glm_5_4 = "glm_5_4"
    glm_5_3 = "glm_5_3"
    glm_5_3_fast = "glm_5_3_fast"
    glm_5_3_prime = "glm_5_3_prime"
    glm_5_3_flash = "glm_5_3_flash"
    glm_5_3_flashx = "glm_5_3_flashx"
    glm_5_3_flashx_legal = "glm_5_3_flashx_legal"
    glm_5_2 = "glm_5_2"
    glm_5_2_fast = "glm_5_2_fast"
    glm_5_1 = "glm_5_1"
    glm_5_turbo = "glm_5_turbo"
    glm_5v_turbo = "glm_5v_turbo"
    glm_5 = "glm_5"
    glm_4_7 = "glm_4_7"
    glm_4_7_flash = "glm_4_7_flash"
    glm_4_6 = "glm_4_6"
    glm_4_6v = "glm_4_6v"
    glm_4_5v = "glm_4_5v"
    glm_4_5 = "glm_4_5"
    glm_4_5_air = "glm_4_5_air"
    glm_4_1v_9b_thinking = "glm_4_1v_9b_thinking"
    glm_z1_32b_0414 = "glm_z1_32b_0414"
    glm_z1_9b_0414 = "glm_z1_9b_0414"
    ernie_light_dt_1_0 = "ernie_light_dt_1_0"
    ernie_4_5_300b_a47b = "ernie_4_5_300b_a47b"
    hunyuan_hy4_1_flash = "hunyuan_hy4_1_flash"
    hunyuan_hy4 = "hunyuan_hy4"
    hunyuan_hy4_flash = "hunyuan_hy4_flash"
    hunyuan_hy3 = "hunyuan_hy3"
    hunyuan_a13b = "hunyuan_a13b"
    hunyuan_a13b_no_thinking = "hunyuan_a13b_no_thinking"
    minimax_m4 = "minimax_m4"
    minimax_m3_1_flash = "minimax_m3_1_flash"
    minimax_m3 = "minimax_m3"
    minimax_m2_7 = "minimax_m2_7"
    minimax_m2_5 = "minimax_m2_5"
    minimax_m2_1 = "minimax_m2_1"
    minimax_m2 = "minimax_m2"
    minimax_m1_80k = "minimax_m1_80k"
    pangu_pro_moe_72b_a16b = "pangu_pro_moe_72b_a16b"
    bytedance_seed_oss_36b = "bytedance_seed_oss_36b"
    bytedance_seed_1_6 = "bytedance_seed_1_6"
    bytedance_seed_1_6_flash = "bytedance_seed_1_6_flash"
    arcee_trinity_large_thinking = "arcee_trinity_large_thinking"
    stepfun_step5 = "stepfun_step5"
    stepfun_step5_preview = "stepfun_step5_preview"
    stepfun_step3_7_flash = "stepfun_step3_7_flash"
    stepfun_step3 = "stepfun_step3"
    mimo_v2_pro = "mimo_v2_pro"
    mimo_v2_flash = "mimo_v2_flash"
    mimo_v2_omni = "mimo_v2_omni"
    mimo_v2_5 = "mimo_v2_5"
    mimo_v2_5_pro = "mimo_v2_5_pro"
    mimo_v2_6_pro = "mimo_v2_6_pro"
    mimo_v2_6_pro_ultraspeed = "mimo_v2_6_pro_ultraspeed"
    mimo_v2_6_flash_mopd = "mimo_v2_6_flash_mopd"
    mimo_v2_6_flash = "mimo_v2_6_flash"
    inkling_2_small = "inkling_2_small"
    inkling_2_mini = "inkling_2_mini"
    inkling = "inkling"
    inkling_small = "inkling_small"
    jev_1_13 = "jev_1_13"
    lfm_2_5_24b_a2b = "lfm_2_5_24b_a2b"
    beam_1_0 = "beam_1_0"
    glimpse = "glimpse"
    xing_4_0_29b_a4b = "xing_4_0_29b_a4b"
    ling_3_2_air = "ling_3_2_air"
    ling_3_1_flash = "ling_3_1_flash"
    lingsante_3_1_air_vl = "lingsante_3_1_air_vl"
    mercury_3 = "mercury_3"
    ternary_bonsai_2_9b = "ternary_bonsai_2_9b"
    ultramarine_1_flash = "ultramarine_1_flash"
    ripple_65b_preview = "ripple_65b_preview"
    nex_n2_6 = "nex_n2_6"
    motif_3 = "motif_3"
    midm_k_3_0_pro = "midm_k_3_0_pro"
    daisyrose_27b = "daisyrose_27b"
    solar_mini_4_5_preview = "solar_mini_4_5_preview"
    amazon_ergo_1_0 = "amazon_ergo_1_0"
    subq_savant_1_5 = "subq_savant_1_5"


class ModelParserID(str, Enum):
    """
    Enumeration of supported model parsers.
    """

    r1_thinking = "r1_thinking"
    optional_r1_thinking = "optional_r1_thinking"


class ModelFormatterID(str, Enum):
    """
    Enumeration of supported model formatters.
    """

    qwen3_style_no_think = "qwen3_style_no_think"


class ModelAdapterId(str, Enum):
    """
    Enumeration of the Kiln adapters that can run a model.
    """

    litellm = "litellm"
    jev = "jev"


class KilnModelProvider(BaseModel):
    """
    Configuration for a specific model provider.

    Attributes:
        name: The provider's identifier
        supports_structured_output: Whether the provider supports structured output formats
        supports_data_gen: Whether the provider supports data generation
        untested_model: Whether the model is untested (typically user added). The supports_ fields are not applicable.
        provider_finetune_id: The finetune ID for the provider, if applicable. Some providers like Fireworks load these from an API.
        structured_output_mode: The mode we should use to call the model for structured output, if it was trained with structured output.
        parser: A parser to use for the model, if applicable
        reasoning_capable: Whether the model is designed to output thinking in a structured format (eg <think></think>). If so we don't use COT across 2 calls, and ask for thinking and final response in the same call.
        tuned_chat_strategy: Used when a model is finetuned with a specific chat strategy, and it's best to use it at call time.
        supports_doc_extraction: Whether the provider is meant to support document extraction
        suggested_for_doc_extraction: Whether the model is suggested for document extraction
        suggested_for_synthetic_user: Whether the model is suggested to play the synthetic user in multi-turn evals: a fast, inexpensive chat model that reads a whole conversation each turn
        multimodal_capable: Whether the model supports multimodal inputs (e.g. images, audio, video, PDFs, etc.)
        multimodal_mime_types: The mime types that the model supports for multimodal inputs (e.g. image/jpeg, video/mp4, application/pdf, etc.)
        multimodal_requires_pdf_as_image: Whether the model requires PDFs to be processed as images
        supports_vision: Whether the model supports vision inputs (e.g. images, video)
        adapter: Which Kiln adapter runs this model. Defaults to LiteLLM; set to jev for decision models served in the System One shape (TypeSafe AI, OpenRouter).
        tags: Labels for agents, true of this provider entry only (for example speed). Allowed tags are in PROVIDER_ENTRY_TAGS in kiln_ai.adapters.model_agent_info.
    """

    name: ModelProviderName
    model_id: str | None = None
    adapter: ModelAdapterId = ModelAdapterId.litellm
    supports_structured_output: bool = True
    supports_data_gen: bool = True
    suggested_for_data_gen: bool = False
    untested_model: bool = False
    provider_finetune_id: str | None = None
    structured_output_mode: StructuredOutputMode = StructuredOutputMode.default
    parser: ModelParserID | None = None
    formatter: ModelFormatterID | None = None
    reasoning_capable: bool = False
    supports_logprobs: bool = False
    suggested_for_evals: bool = False
    supports_function_calling: bool = True
    uncensored: bool = False
    suggested_for_uncensored_data_gen: bool = False
    tuned_chat_strategy: ChatStrategy | None = None
    supports_doc_extraction: bool = False
    suggested_for_doc_extraction: bool = False
    suggested_for_synthetic_user: bool = False
    multimodal_capable: bool = False
    multimodal_mime_types: List[str] | None = None
    multimodal_requires_pdf_as_image: bool = False
    supports_vision: bool = False

    # We need a more generalized way to handle custom provider parameters.
    # Making them quite declarative here for now, isolating provider specific logic
    # to this file. Later I should be able to override anything in this file via config.
    r1_openrouter_options: bool = False
    require_openrouter_reasoning: bool = False
    logprobs_openrouter_options: bool = False
    openrouter_skip_required_parameters: bool = False

    # OpenRouter-specific payload toggle for thinking effort.
    # When true, send `reasoning: {effort: <level>}` instead of `reasoning_effort`.
    # Use only for OpenRouter models that require the reasoning-object format.
    openrouter_reasoning_object: bool = False
    # We call LiteLLM with drop_params=True, so it drops OpenAI params it thinks the model
    # does not support. It decides from its model cost map, which can be missing a model
    # (or be the older bundled copy when the remote map can't be fetched). List params
    # this provider is known to accept here, and they are sent regardless. Not for providers
    # where LiteLLM translates the param (eg Anthropic, Gemini): it would send both forms.
    litellm_allowed_openai_params: List[str] | None = None
    available_thinking_levels: dict[str, str] | None = None
    default_thinking_level: str | None = None
    ollama_model_aliases: List[str] | None = None
    anthropic_extended_thinking: bool = False
    # Opus 4.7/4.8 default thinking display to "omitted" (empty thinking text, signature
    # only). Set this for those models to request the readable reasoning summary.
    anthropic_summarized_thinking: bool = False
    # The summary mode sent to OpenAI as reasoning.summary, passed as-is. Only sent
    # when the user turned on reasoning summaries for their OpenAI connection.
    openai_reasoning_summary: str | None = None
    gemini_reasoning_enabled: bool = False
    # Can only specify top_p or temp, not both. Opus 4.1 and Sonnet 4.5 for example.
    temp_top_p_exclusive: bool = False

    # some models on siliconflow allow dynamically disabling thinking
    # currently only supported by Qwen3 and tencent/Hunyuan-A13B-Instruct
    # ref: https://docs.siliconflow.cn/cn/api-reference/chat-completions/chat-completions
    siliconflow_enable_thinking: bool | None = None
    # enable this flag to make reasoning optional for structured output
    # some reasoning models on siliconflow do not return any reasoning for structured output
    # this is not uniform nor documented, so we need to test each model
    reasoning_optional_for_structured_output: bool | None = None

    # models have rate limits, which become very relevant when doing heavy processing like in RAG
    # this RPM gives a rough estimate of how many requests we should allow to run in parallel, it is
    # not exact and real rate limit rules are much more complex
    max_parallel_requests: int | None = None

    # For openai_compatible providers: the name of the custom provider (user specified)
    openai_compatible_provider_name: str | None = None

    # The model is deprecated and no longer supported on a specific provider
    deprecated: bool = False

    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_openrouter_reasoning_object(self) -> "KilnModelProvider":
        if (
            self.openrouter_reasoning_object
            and self.name != ModelProviderName.openrouter
        ):
            raise ValueError(
                "openrouter_reasoning_object can only be true when provider is openrouter"
            )
        return self

    @model_validator(mode="after")
    def validate_default_thinking_level(self) -> "KilnModelProvider":
        if self.available_thinking_levels:
            if (
                self.default_thinking_level
                not in self.available_thinking_levels.values()
            ):
                raise ValueError(
                    "default_thinking_level must be one of the available_thinking_levels values"
                )
        return self


MODEL_TYPE_LLM = "llm"
MODEL_TYPE_DECISION = "decision"


class KilnModel(BaseModel):
    """
    Configuration for a specific AI model.

    Attributes:
        family: The model's architecture family
        name: The model's identifier
        friendly_name: Human-readable name for the model
        providers: List of providers that offer this model
        supports_structured_output: Whether the model supports structured output formats
        editorial_notes: Short text for people, shown in the Kiln UI.
        agent_notes: Notes for an agent that chooses or configures the model, such as the Harness Tuner optimizer or the Kiln assistant: strengths, weaknesses and quirks compared with models at the same price. The rules are in kiln_ai.adapters.model_agent_info.
        tags: Labels for agents, true of the model on every provider. Allowed tags are in MODEL_TAGS in kiln_ai.adapters.model_agent_info.
        model_type: What kind of model this is. Known values are MODEL_TYPE_LLM ("llm", the default: a model that generates text) and MODEL_TYPE_DECISION ("decision": a model that answers typed questions about its input with probabilities and never generates text, run through the Jev adapter). A newer remote config can add types, so consumers must not treat an unrecognised value as "llm".
    """

    family: str
    name: str
    friendly_name: str
    providers: List[KilnModelProvider]
    model_type: str = MODEL_TYPE_LLM

    # Editorial
    featured_rank: int | None = None
    editorial_notes: str | None = None
    agent_notes: str | None = None
    tags: list[str] = Field(default_factory=list)


GPT_5_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GPT_5_2_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GPT_5_4_OPENAI_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GPT_5_4_PRO_OPENAI_THINKING_LEVELS = {
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

# GPT-6 Astra supports reasoning effort levels low/medium/high/xhigh/max with a
# default of medium. Unlike the GPT-5.x models it does NOT support `none` or
# `minimal`, and it adds a new `max` level, so it needs its own constant.
# GPT-6.1 Sol and MiniMax M4 on OpenRouter use the same levels.
GPT_6_ASTRA_OPENAI_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

# GPT-6 Sol and Luna support the same levels as Astra plus `none`, and default
# to medium. https://developers.openai.com/api/docs/models/gpt-6-sol
GPT_6_OPENAI_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

# OpenAI direct hides `max` on GPT-6 Astra, Sol and Luna and on GPT-6.1 Sol and Terra.
# /v1/chat/completions rejects `max` for these models with a 400; only /v1/responses
# accepts it. LiteLLM sends a call to Responses only when tools are attached or a
# reasoning summary is requested, so a `max` run without either fails. Restore `max`
# once every call to these models goes to Responses.
GPT_6_ASTRA_OPENAI_DIRECT_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GPT_6_OPENAI_DIRECT_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

# GPT-6.1 Sol, GPT-6.2 Sol, GPT-6.2 Astra and GPT-6.3 Astra also reject `none` and `minimal`
# on both endpoints. https://developers.openai.com/api/docs/models/gpt-6.1-sol
GPT_6_1_SOL_OPENAI_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GPT_5_1_OPENAI_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

GPT_5_2_OPENAI_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GPT_5_2_PRO_OPENAI_THINKING_LEVELS = {
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

GEMINI_3_PRO_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

GEMINI_3_FLASH_THINKING_LEVELS = {
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

GEMINI_4_HYDROGEN_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

# Gemini 4 Hydrogen and Neon on the Gemini API and Vertex. Google lists xhigh too, but
# LiteLLM rejects `xhigh` as a Gemini reasoning_effort, so it is left out here.
GEMINI_4_HYDROGEN_GEMINI_API_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

GEMMA_4_THINKING_LEVELS = {
    "Off": "none",
    "On": "high",
}

GPT_5_OPENAI_THINKING_LEVELS = {
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}


# For Claude models without an effort list on OpenRouter, OpenRouter turns the
# effort into a thinking-token budget, so "minimal" is a real level here.
CLAUDE_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

CLAUDE_EFFORT_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

CLAUDE_4_6_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

CLAUDE_ANTHROPIC_EFFORT_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

CLAUDE_SONNET_5_ANTHROPIC_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

CLAUDE_SONNET_5_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

# Fable 5 requires reasoning and cannot disable it, so "none" is omitted (unlike
# the standard Claude OpenRouter levels which default to "none").
CLAUDE_FABLE_5_OPENROUTER_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

CLAUDE_OPUS_4_7_ANTHROPIC_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

CLAUDE_OPUS_4_8_ANTHROPIC_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

CLAUDE_OPUS_5_ANTHROPIC_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

# Claude Opus 5.5 and Sonnet 5.5 support the same five effort levels as Opus 5
# and Sonnet 5, but thinking={"type": "disabled"} is a 400 on both at every
# effort level (Opus 5.5 always thinks; Sonnet 5.5 only offers "between_tools"
# as its lowest setting), so "none" is omitted. The API default is medium on
# Opus 5.5 and high on Sonnet 5.5.
# https://platform.claude.com/docs/en/build-with-claude/effort
CLAUDE_5_5_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

CLAUDE_FABLE_5_ANTHROPIC_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

# OpenRouter levels follow `reasoning.supported_efforts` in its model list.
# OpenRouter maps an unlisted effort to a listed one, so an extra level would
# run a different effort than its label says.
DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "High": "high",
}

DEEPSEEK_V4_PRO_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "High": "high",
    "Extra High": "xhigh",
}

GROK_4_3_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

# Fugu Ultra: reasoning is mandatory (no "none"); OpenRouter exposes only high/xhigh/max.
FUGU_ULTRA_OPENROUTER_THINKING_LEVELS = {
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

INKLING_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Max": "max",
}

# Inkling 2 Small on OpenRouter and Cloudflare. Cloudflare also lists `none`, but
# it still returns reasoning there, so neither provider offers an Off level.
INKLING_2_SMALL_THINKING_LEVELS = {
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Max": "max",
}

KIMI_K3_OPENROUTER_THINKING_LEVELS = {
    "Low": "low",
    "High": "high",
    "Max": "max",
}

GROK_4_5_OPENROUTER_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

# Groq restricts reasoning_effort on Qwen 3.6 to `none` or `default`; any other
# value is rejected with "`reasoning_effort` must be one of `none` or `default`".
QWEN_3P6_GROQ_THINKING_LEVELS = {
    "Off": "none",
    "On": "default",
}

# Muse Spark Open's chat template accepts only low/medium/high/xhigh, and
# OpenRouter rejects "none" (reasoning cannot be turned off).
MUSE_SPARK_OPEN_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
}

QWEN_4_MAX_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "High": "high",
    "Extra High": "xhigh",
}

QWEN_3P8_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

# Groq caps Qwen 3.8 27B output at 2048 tokens unless max_completion_tokens is
# set, and `high` reasoning alone exceeds that (finish_reason "length", empty
# content), so Groq omits it.
QWEN_3P8_GROQ_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
}

# Fireworks: Muse Spark Open accepts "xhigh" but reasons no longer than with "high",
# so Extra High is left out here.
MUSE_SPARK_OPEN_FIREWORKS_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "High": "high",
}

# OpenRouter rejects "none" for Muse Ember (reasoning cannot be turned off).
MUSE_EMBER_OPENROUTER_THINKING_LEVELS = {
    "Minimal": "minimal",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

DAISYROSE_27B_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "Extra High": "xhigh",
}

# OpenRouter also lists `minimal`, but Solar Mini 4.5 Preview returns no
# reasoning at that effort, so the entry does not offer it.
SOLAR_MINI_4_5_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "Medium": "medium",
    "High": "high",
    "Extra High": "xhigh",
    "Max": "max",
}

NEX_N2_6_OPENROUTER_THINKING_LEVELS = {
    "Medium": "medium",
    "High": "high",
}

ERNIE_LIGHT_DT_OPENROUTER_THINKING_LEVELS = {
    "Off/None": "none",
    "Low": "low",
    "High": "high",
    "Max": "max",
}

# Fireworks: GLM 5.3 Flash is thinking-only ("none" is rejected). With no
# reasoning_effort it reasons as long as with "max", so "max" is the default.
# Fireworks does not document its levels for this model. It accepts "medium", but
# measured on Fireworks "medium" reasons the same as "high", so Medium is left out.
GLM_5P3_FLASH_FIREWORKS_THINKING_LEVELS = {
    "Low": "low",
    "High": "high",
    "Max": "max",
}

# Cloudflare levels mirror `reasoning_effort.supported_efforts` in Cloudflare's
# model catalog. Cloudflare silently remaps any other value (`normalizes_to`),
# so an extra level would run a different effort than its label says.
DEEPSEEK_V4_1_FLASH_CLOUDFLARE_THINKING_LEVELS = {
    "Off": "none",
    "Low": "low",
    "High": "high",
    "Max": "max",
}

# The catalog lists `none` for DeepSeek V4 Pro 0813 and V4 Flash 0731, but both
# still return reasoning with it, so there is no Off level.
DEEPSEEK_V4_CLOUDFLARE_THINKING_LEVELS = {
    "Low": "low",
    "High": "high",
    "Max": "max",
}

# Reasoning is mandatory on GLM 5.3 and GLM 5.3 Flash, so there is no Off level.
GLM_5_3_CLOUDFLARE_THINKING_LEVELS = {
    "Low": "low",
    "High": "high",
    "Max": "max",
}

# The catalog lists `none` for GLM 5.2, but the model still returns reasoning
# with it, so there is no Off level.
GLM_5_2_CLOUDFLARE_THINKING_LEVELS = {
    "High": "high",
    "Max": "max",
}

KIMI_K2_6_CLOUDFLARE_THINKING_LEVELS = {
    "Off": "none",
    "High": "high",
}

# Cloudflare rejects `high` for Qwen 3.8 27B: "Supported types are xhigh
# (default), medium, and low."
QWEN_3P8_CLOUDFLARE_THINKING_LEVELS = {
    "Low": "low",
    "Medium": "medium",
    "Extra High": "xhigh",
}


built_in_models: List[KilnModel] = [
    # GPT 6.3 Astra
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_3_astra,
        friendly_name="GPT-6.3 Astra",
        featured_rank=2,
        agent_notes=(
            "Description: OpenAI's top-tier reasoning model in the GPT-6.3 generation, for complex coding, visual design and research.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. Astra is the top tier, above GPT-6.2 Sol. Replaced GPT-6.2 Astra.\n"
            "Behavior: At low and medium effort it often answers short tasks without reasoning, so no reasoning text or summary comes back; high effort and above reason reliably."
        ),
        tags=["current", "recommended"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-6.3-astra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_1_SOL_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.3-astra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.2 Astra Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_2_astra_pro,
        friendly_name="GPT-6.2 Astra Pro",
        agent_notes=(
            "Description: Pro-compute variant of GPT-6.2 Astra with extended reasoning.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra, each with an optional Pro variant. The first Astra Pro model in Kiln, above GPT-6.2 Astra.\n"
            "Same weights: GPT-6.2 Astra is the standard version; Astra Pro serves the same model in OpenAI's pro reasoning mode, which spends far more reasoning per task."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.2-astra-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.2 Astra
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_2_astra,
        friendly_name="GPT-6.2 Astra",
        agent_notes=(
            "Description: OpenAI's top-tier model in the GPT-6.2 generation.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. Astra is the top tier, above GPT-6.2 Sol. Replaced GPT-6 Astra.\n"
            "Superseded by: GPT-6.3 Astra, which scores higher on the Artificial Analysis Intelligence Index.\n"
            "Same weights: GPT-6.2 Astra Pro serves the same model in OpenAI's pro reasoning mode, which spends far more reasoning per task.\n"
            "Behavior: At low and medium effort it often answers short tasks without reasoning, so no reasoning text or summary comes back; high effort and above reason reliably."
        ),
        tags=[],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-6.2-astra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_1_SOL_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.2-astra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.2 Sol Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_2_sol_pro,
        friendly_name="GPT-6.2 Sol Pro",
        agent_notes=(
            "Description: Pro-compute variant of GPT-6.2 Sol with extended reasoning.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra, each with an optional Pro variant. Replaced GPT-6.1 Sol Pro.\n"
            "Same weights: GPT-6.2 Sol is the standard version; Sol Pro serves the same model in OpenAI's pro reasoning mode, which spends far more reasoning per task."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.2-sol-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.2 Sol
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_2_sol,
        friendly_name="GPT-6.2 Sol",
        agent_notes=(
            "Description: OpenAI's balanced high-tier model in the GPT-6.2 generation.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. A step down from GPT-6.2 Astra, above GPT-6.1 Terra. Replaced GPT-6.1 Sol.\n"
            "Same weights: GPT-6.2 Sol Pro serves the same model in OpenAI's pro reasoning mode, which spends far more reasoning per task.\n"
            "Behavior: At low and medium effort it often answers short tasks without reasoning, so no reasoning text or summary comes back; high effort and above reason reliably."
        ),
        tags=["current", "recommended", "top_value"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-6.2-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_1_SOL_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.2-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.1 Sol Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_1_sol_pro,
        friendly_name="GPT-6.1 Sol Pro",
        agent_notes=(
            "Description: Pro-compute variant of GPT-6.1 Sol with extended reasoning.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra, each with an optional Pro variant. Replaced GPT-6 Sol Pro.\n"
            "Superseded by: GPT-6.2 Sol Pro, the Pro variant at the Sol level in the GPT-6.2 generation."
        ),
        tags=["top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="openai/gpt-6.1-sol-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.1 Sol
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_1_sol,
        friendly_name="GPT-6.1 Sol",
        featured_rank=4,
        editorial_notes="OpenAI's balanced GPT-6.1 model. Near-Astra quality at a mid-tier price.",
        agent_notes=(
            "Description: OpenAI's balanced high-tier model in the GPT-6.1 generation.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. A step down from GPT-6 Astra, much stronger than GPT-6.1 Terra. Replaced GPT-6 Sol.\n"
            "Superseded by: GPT-6.2 Sol, the Sol-level model of the GPT-6.2 generation.\n"
            "Strengths: Steady quality in multi-turn tool use; near GPT-6 Astra on reasoning."
        ),
        tags=["top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="gpt-6.1-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_1_SOL_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="openai/gpt-6.1-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.1 Terra Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_1_terra_pro,
        friendly_name="GPT-6.1 Terra Pro",
        agent_notes=(
            "Description: Pro-compute variant of GPT-6.1 Terra with extended reasoning.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra, each with an optional Pro variant. First Terra Pro model."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.1-terra-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6.1 Terra
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_1_terra,
        friendly_name="GPT-6.1 Terra",
        editorial_notes="OpenAI's mid-tier GPT-6.1 model. Strong reasoning and multimodal at a lower cost.",
        agent_notes=(
            "Description: OpenAI's mid-tier model in the GPT-6.1 generation.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. A large step up from GPT-6 Luna, a step down from GPT-6.1 Sol. Replaced GPT-5.6 Terra.\n"
            "Useful for: Mid-price pick with near-Sonnet-level quality at much lower cost per task.\n"
            "Strengths: Good speed-to-quality ratio; strong at writing and visual reasoning."
        ),
        tags=["current", "recommended", "top_value", "top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-6.1-terra",
                structured_output_mode=StructuredOutputMode.json_schema,
                # `max` is hidden for the reason given above
                # GPT_6_ASTRA_OPENAI_DIRECT_THINKING_LEVELS.
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6.1-terra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6 Astra
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_astra,
        friendly_name="GPT-6 Astra",
        editorial_notes="OpenAI's flagship GPT-6 model. Powerful reasoning and multimodal.",
        agent_notes=(
            "Description: OpenAI's most capable model, the top of the GPT-6 lineup.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. Astra is the top tier, above GPT-6.1 Sol.\n"
            "Superseded by: GPT-6.2 Astra, the Astra-level model of the GPT-6.2 generation.\n"
            "Strengths: Leads on hard reasoning and computer use among OpenAI models."
        ),
        tags=["top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="gpt-6-astra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_DIRECT_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="openai/gpt-6-astra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6 Sol Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_sol_pro,
        friendly_name="GPT-6 Sol Pro",
        agent_notes=(
            "Description: Pro-compute variant of GPT-6 Sol with extended reasoning.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra, each with an optional Pro variant. Below GPT-6 Astra.\n"
            "Superseded by: GPT-6.1 Sol Pro, the updated Pro variant at the Sol level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="openai/gpt-6-sol-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6 Sol
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_sol,
        friendly_name="GPT-6 Sol",
        editorial_notes="OpenAI's previous-generation balanced GPT-6 model. Strong reasoning and multimodal at a mid-tier price.",
        agent_notes=(
            "Description: OpenAI's Sol-tier model in the GPT-6 generation.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. Below GPT-6 Astra, above GPT-6 Luna.\n"
            "Superseded by: GPT-6.1 Sol, which matches or exceeds it at the Sol level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-6-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_DIRECT_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-6-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6 Luna Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_luna_pro,
        friendly_name="GPT-6 Luna Pro",
        agent_notes=(
            "Description: Pro-compute variant of GPT-6 Luna with extended reasoning.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra, each with an optional Pro variant. First Luna Pro model."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="openai/gpt-6-luna-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 6 Luna
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_6_luna,
        friendly_name="GPT-6 Luna",
        featured_rank=13,
        editorial_notes="OpenAI's fast, cost-efficient GPT-6 model. Optimized for speed and high-volume tasks.",
        agent_notes=(
            "Description: OpenAI's smallest and most efficient model in the GPT-6 lineup.\n"
            "Lineup: OpenAI's ladder is Luna < Terra < Sol < Astra. Luna is the entry tier, below GPT-6.1 Terra.\n"
            "Useful for: High-volume classification, extraction, routing, and subagent tasks."
        ),
        tags=["current", "recommended", "top_value", "top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="gpt-6-luna",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_DIRECT_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="openai/gpt-6-luna",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_6_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.6 Sol
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_6_sol,
        friendly_name="GPT-5.6 Sol",
        editorial_notes="OpenAI's previous-generation flagship GPT model. Powerful reasoning and multimodal.",
        agent_notes=(
            "Description: Flagship of the GPT-5.6 generation.\n"
            "Lineup: GPT-5.6 introduced the Luna < Terra < Sol naming. Sol was the top tier.\n"
            "Superseded by: GPT-6 Sol, then GPT-6.1 Sol."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.6-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.6-sol",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.6 Terra
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_6_terra,
        friendly_name="GPT-5.6 Terra",
        featured_rank=9,
        editorial_notes="OpenAI's balanced GPT-5.6 model. Strong reasoning and multimodal at a lower cost.",
        agent_notes=(
            "Description: Mid-tier model of the GPT-5.6 generation.\n"
            "Lineup: GPT-5.6 introduced the Luna < Terra < Sol naming. Terra was the mid tier.\n"
            "Superseded by: GPT-6.1 Terra, which is stronger at the Terra level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="gpt-5.6-terra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="openai/gpt-5.6-terra",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.6 Luna
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_6_luna,
        friendly_name="GPT-5.6 Luna",
        editorial_notes="OpenAI's previous-generation fast, cost-efficient model. Optimized for speed and high-volume tasks.",
        agent_notes=(
            "Description: Budget model of the GPT-5.6 generation.\n"
            "Lineup: GPT-5.6 introduced the Luna < Terra < Sol naming. Luna was the entry tier.\n"
            "Superseded by: GPT-6 Luna, which is stronger at the Luna level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                suggested_for_synthetic_user=True,
                model_id="gpt-5.6-luna",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_synthetic_user=True,
                model_id="openai/gpt-5.6-luna",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for these models).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.5
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_5,
        friendly_name="GPT-5.5",
        editorial_notes="OpenAI's most capable GPT model. Powerful reasoning and multimodal.",
        agent_notes=(
            "Description: OpenAI's default model before the GPT-5.6 generation.\n"
            "Lineup: Sat between the GPT-5.4 and GPT-5.6 lineups, roughly at the Sol tier.\n"
            "Superseded by: GPT-5.6 Sol, then GPT-6.1 Sol."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                # Use OpenRouter's reasoning object so reasoning is preserved
                # when tools are sent (the bare reasoning_effort param is
                # silently dropped on tool calls for openai/gpt-5.5).
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.4 Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_4_pro,
        friendly_name="GPT-5.4 Pro",
        agent_notes=(
            "Description: High-compute variant of GPT-5.4 for demanding reasoning.\n"
            "Lineup: GPT-5.4's ladder was Nano < Mini < base < Pro. Pro was the top tier.\n"
            "Superseded by: GPT-6 Astra and GPT-6.1 Sol Pro, which deliver stronger reasoning."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.4-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_PRO_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.4-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_PRO_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.4
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_4,
        friendly_name="GPT-5.4",
        editorial_notes="OpenAI's most capable GPT model. Powerful reasoning and multimodal.",
        agent_notes=(
            "Description: OpenAI's mid-generation model, the first GPT with computer use.\n"
            "Lineup: GPT-5.4's ladder was Nano < Mini < base < Pro. The base model sat roughly at the Sol tier.\n"
            "Superseded by: GPT-5.5, then GPT-5.6 Sol, then GPT-6.1 Sol."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.4",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.4",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.4 Mini
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_4_mini,
        friendly_name="GPT-5.4 Mini",
        agent_notes=(
            "Description: Compact model in the GPT-5.4 generation.\n"
            "Lineup: GPT-5.4's ladder was Nano < Mini < base < Pro. Mini sat between Nano and base.\n"
            "Superseded by: GPT-6 Luna, which is stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.4-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.4-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.4 Nano
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_4_nano,
        friendly_name="GPT-5.4 Nano",
        agent_notes=(
            "Description: The smallest model in the GPT-5.4 generation.\n"
            "Lineup: GPT-5.4's ladder was Nano < Mini < base < Pro. Nano was the entry tier.\n"
            "Superseded by: GPT-6 Luna, which is stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.4-nano",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.4-nano",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_4_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.3 Instant
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_3_chat,
        friendly_name="GPT-5.3 Instant",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.3-chat-latest",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.3-chat",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.2 Pro
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_2_pro,
        friendly_name="GPT-5.2 Pro",
        agent_notes=(
            "Description: High-compute variant of GPT-5.2.\n"
            "Lineup: GPT-5.2 had a base and a Pro tier. Pro used more compute per request.\n"
            "Superseded by: GPT-5.4 Pro, then GPT-6 Astra."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.2-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_2_PRO_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                openai_reasoning_summary="auto",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.2-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_2_PRO_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.2
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_2,
        friendly_name="GPT-5.2",
        agent_notes=(
            "Description: An earlier model in the GPT-5 generation.\n"
            "Lineup: Below GPT-5.4 and GPT-5.5 in OpenAI's progression.\n"
            "Superseded by: GPT-5.4, then GPT-5.6 Sol."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.2",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_2_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.2",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_2_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.2 Chat
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_2_chat,
        friendly_name="GPT-5.2 Chat",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.2-chat-latest",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.2-chat",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_2_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5.1
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_1,
        friendly_name="GPT-5.1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_1_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_1_OPENAI_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5,
        friendly_name="GPT-5",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                supports_logprobs=False,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5 Mini
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_mini,
        friendly_name="GPT-5 Mini",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5-mini",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5 Nano
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_nano,
        friendly_name="GPT-5 Nano",
        editorial_notes="OpenAI on a budget. 3% the cost of GPT 5. Great for easier tasks.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5-nano",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-5-nano",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 5 Chat
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_5_chat,
        friendly_name="GPT-5 Chat",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-5-chat-latest",
                deprecated=True,
                # Oddly no json_schema support for this model.
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                available_thinking_levels=GPT_5_OPENAI_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_function_calling=False,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GPT 4.1
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_4_1,
        friendly_name="GPT 4.1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-4.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-4.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                # OpenRouter does not return the logprobs for this model
                supports_logprobs=False,
                # logprobs_openrouter_options does not help this particular
                # model at the moment
                # logprobs_openrouter_options=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="gpt-4.1",
            ),
        ],
    ),
    # GPT 4.1 Mini
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_4_1_mini,
        friendly_name="GPT 4.1 Mini",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-4.1-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-4.1-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                # OpenRouter does not return the logprobs for this model
                supports_logprobs=False,
                # logprobs_openrouter_options does not help this particular
                # model at the moment
                # logprobs_openrouter_options=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="gpt-4.1-mini",
            ),
        ],
    ),
    # GPT 4.1 Nano
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_4_1_nano,
        friendly_name="GPT 4.1 Nano",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-4.1-nano",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-4.1-nano",
                structured_output_mode=StructuredOutputMode.json_schema,
                # OpenRouter does not return the logprobs for this model
                supports_logprobs=False,
                # logprobs_openrouter_options does not help this particular
                # model at the moment
                # logprobs_openrouter_options=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="gpt-4.1-nano",
            ),
        ],
    ),
    # GPT 4o
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_4o,
        friendly_name="GPT 4o",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-4o",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-4o",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                logprobs_openrouter_options=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="gpt-4o",
            ),
        ],
    ),
    # GPT 4o Mini
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_4o_mini,
        friendly_name="GPT 4o Mini",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="gpt-4o-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-4o-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_logprobs=True,
                logprobs_openrouter_options=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="gpt-4o-mini",
            ),
        ],
    ),
    # GPT o4 Mini Low
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o4_mini_low,
        friendly_name="GPT o4 Mini - Low",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o4-mini",
                deprecated=True,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o4-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
            ),
        ],
    ),
    # GPT o4 Mini Medium
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o4_mini_medium,
        friendly_name="GPT o4 Mini - Medium",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o4-mini",
                deprecated=True,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o4-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/o4-mini",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # GPT o4 Mini High
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o4_mini_high,
        friendly_name="GPT o4 Mini - High",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o4-mini",
                deprecated=True,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o4-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/o4-mini-high",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # GPT o3 Low
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o3_low,
        friendly_name="GPT o3 - Low",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o3",
                deprecated=True,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o3",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
            ),
        ],
    ),
    # GPT o3 Medium
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o3_medium,
        friendly_name="GPT o3 - Medium",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o3",
                deprecated=True,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o3",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
            ),
        ],
    ),
    # GPT o3 High
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o3_high,
        friendly_name="GPT o3 - High",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o3",
                deprecated=True,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o3",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
            ),
        ],
    ),
    # GPT o3 Mini Low
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o3_mini_low,
        friendly_name="GPT o3 Mini - Low",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o3-mini",
                deprecated=True,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o3-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
            ),
        ],
    ),
    # GPT o3 Mini Medium
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o3_mini_medium,
        friendly_name="GPT o3 Mini - Medium",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o3-mini",
                deprecated=True,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o3-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
            ),
        ],
    ),
    # GPT o3 Mini High
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o3_mini_high,
        friendly_name="GPT o3 Mini - High",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o3-mini",
                deprecated=True,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o3-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
            ),
        ],
    ),
    # GPT OSS 120B
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_oss_120b,
        friendly_name="GPT OSS 120B",
        editorial_notes="OpenAI's capable open-weight model. Speeds of >1,000 tokens/s on Cerebras and Groq.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-oss-120b:exacto",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="openai/gpt-oss-120b",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="gpt-oss-120b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/gpt-oss-120b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gpt-oss:120b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="openai/gpt-oss-120b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
            ),
        ],
    ),
    # GPT OSS 20B
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_oss_20b,
        friendly_name="GPT OSS 20B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="openai/gpt-oss-20b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="openai/gpt-oss-20b",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/gpt-oss-20b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gpt-oss:20b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
        ],
    ),
    # GPT o1 Low
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o1_low,
        friendly_name="GPT o1 - Low",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o1",
                deprecated=True,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o1",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Low": "low"},
                default_thinking_level="low",
            ),
        ],
    ),
    # GPT o1 Medium
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o1_medium,
        friendly_name="GPT o1 - Medium",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o1",
                deprecated=True,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o1",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"Medium": "medium"},
                default_thinking_level="medium",
            ),
        ],
    ),
    # GPT o1 High
    KilnModel(
        family=ModelFamily.gpt,
        name=ModelName.gpt_o1_high,
        friendly_name="GPT o1 - High",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openai,
                model_id="o1",
                deprecated=True,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.azure_openai,
                model_id="o1",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels={"High": "high"},
                default_thinking_level="high",
            ),
        ],
    ),
    # Claude Fable 5.2
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_fable_5_2,
        friendly_name="Claude Fable 5.2",
        featured_rank=1,
        editorial_notes="Anthropic's most powerful publicly-available model (Mythos-class), with gains over Fable 5.1 in coding, reasoning and vision.",
        agent_notes=(
            "Description: Anthropic's most capable model, the top of the Claude lineup.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Replaced Claude Fable 5.1.\n"
            "Strengths: Built for demanding reasoning and long-horizon agentic work."
        ),
        tags=["current", "recommended", "top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-fable-5.2",
                # OpenRouter routes Claude Fable to Bedrock/Azure backends that ignore response_format json_schema while reasoning is on (returns prose); use prompt-injected JSON instructions instead.
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_FABLE_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-fable-5-2",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_FABLE_5_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Fable 5.1
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_fable_5_1,
        friendly_name="Claude Fable 5.1",
        editorial_notes="Anthropic's Mythos-class model in the Fable 5.1 generation. Strong across software engineering, knowledge work, and vision.",
        agent_notes=(
            "Description: Anthropic's Fable-tier model before the 5.2 release.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Fable is the top tier, above Opus.\n"
            "Superseded by: Claude Fable 5.2, which improved on reasoning and agentic tasks."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="anthropic/claude-fable-5.1",
                # OpenRouter routes Claude Fable to Bedrock/Azure backends that ignore response_format json_schema while reasoning is on (returns prose); use prompt-injected JSON instructions instead.
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_FABLE_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="claude-fable-5-1",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_FABLE_5_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Fable 5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_fable_5,
        friendly_name="Claude Fable 5",
        editorial_notes="Anthropic's previous-generation Mythos-class model. Strong across software engineering, knowledge work, and vision.",
        agent_notes=(
            "Description: The first model in the Fable tier.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Fable was introduced with this model.\n"
            "Superseded by: Claude Fable 5.1, then Claude Fable 5.2.\n"
            "Useful for: Creative writing, analysis, and controlled agent workflows."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-fable-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_FABLE_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-fable-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_FABLE_5_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_5_6,
        friendly_name="Claude Opus 5.6",
        featured_rank=3,
        editorial_notes="Anthropic's Opus model in the 5.6 generation. Built for demanding reasoning, coding and long-horizon agentic work, with large gains in vision over Opus 5.5.",
        agent_notes=(
            "Description: Anthropic's Opus-tier model in the 5.6 generation, for demanding reasoning, coding and long-horizon agentic work.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Replaced Claude Opus 5.5; below Claude Fable 5.2.\n"
            "Behavior: Very verbose at the highest effort: Artificial Analysis counted about 199k output tokens per Intelligence Index task at Max, so cost per task is high."
        ),
        tags=["current", "recommended"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="anthropic/claude-opus-5.6",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="claude-opus-5-6",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 5.5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_5_5,
        friendly_name="Claude Opus 5.5",
        editorial_notes="Anthropic's Opus model in the 5.5 generation. Built for long-running agentic coding and knowledge work.",
        agent_notes=(
            "Description: Anthropic's Opus-tier model in the 5.5 generation, for complex coding and agentic work.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Replaced Claude Opus 5.\n"
            "Superseded by: Claude Opus 5.6, which is stronger, above all in vision and agentic coding.\n"
            "Strengths: Strong at long-running autonomous coding, large-scale refactoring, and complex systems engineering."
        ),
        tags=["top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-5.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-5-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_5,
        friendly_name="Claude Opus 5",
        editorial_notes="Anthropic's previous flagship Opus model. Expensive, but still very strong.",
        agent_notes=(
            "Description: Anthropic's Opus-tier model before the 5.5 generation.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Below Claude Fable 5.\n"
            "Superseded by: Claude Opus 5.5, which is stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_EFFORT_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_OPUS_5_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 4.8
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_4_8,
        friendly_name="Claude Opus 4.8",
        agent_notes=(
            "Description: The peak of the Opus 4.x line.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Opus 4.8 was the last in the 4.x series.\n"
            "Superseded by: Claude Opus 5, then Claude Opus 5.5."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-4.8",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_EFFORT_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-4-8",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_OPUS_4_8_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 4.7
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_4_7,
        friendly_name="Claude Opus 4.7",
        agent_notes=(
            "Description: An Opus model in the 4.x line with a new tokenizer.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Below Opus 4.8 in the 4.x progression.\n"
            "Superseded by: Claude Opus 4.8, then Claude Opus 5.5."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-4.7",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_EFFORT_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-4-7",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_OPUS_4_7_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 4.6
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_4_6,
        friendly_name="Claude Opus 4.6",
        agent_notes=(
            "Description: An Opus model in the 4.x line.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Below Opus 4.7 in the 4.x progression.\n"
            "Superseded by: Claude Opus 4.7, then Claude Opus 5.5."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-4.6",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_4_6_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-4-6",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_ANTHROPIC_EFFORT_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 4.5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_4_5,
        friendly_name="Claude Opus 4.5",
        agent_notes=(
            "Description: The first Opus model with extended thinking.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Opus 4.5 started the 4.x series.\n"
            "Superseded by: Claude Opus 4.6, then Claude Opus 5.5."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-4.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-4-5-20251101",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_ANTHROPIC_EFFORT_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Opus 4.1
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_4_1,
        friendly_name="Claude Opus 4.1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-4.1",
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-4-1-20250805",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
                temp_top_p_exclusive=True,
            ),
        ],
    ),
    # Claude Opus 4
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_opus_4,
        friendly_name="Claude Opus 4",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-opus-4",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-opus-4-20250514",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_sonnet_5_6,
        friendly_name="Claude 5.6 Sonnet",
        featured_rank=10,
        editorial_notes="Anthropic's Sonnet model in the 5.6 generation, for everyday coding, agents and high-volume knowledge work. A large step up from Sonnet 5.5 at the same per-token price.",
        agent_notes=(
            "Description: Anthropic's Sonnet-tier model in the 5.6 generation, for high-volume coding, agentic and everyday knowledge work.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Replaced Claude Sonnet 5.5; a step down from Claude Opus 5.6.\n"
            "Behavior: Very verbose at the highest effort: Artificial Analysis counted about 221k output tokens per Intelligence Index task at Max, so cost per task is high."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="anthropic/claude-sonnet-5.6",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="claude-sonnet-5-6",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Sonnet 5.5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_sonnet_5_5,
        friendly_name="Claude 5.5 Sonnet",
        editorial_notes="Anthropic's fast Claude model for everyday coding, agents, and knowledge work. Strong quality at a mid-tier price.",
        agent_notes=(
            "Description: Anthropic's balanced model combining speed and intelligence.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Replaced Claude Sonnet 5.\n"
            "Superseded by: Claude Sonnet 5.6, which is stronger and more dependable on high-volume work.\n"
            "Strengths: Strong at coding, data analysis, and agentic tool use with fast response times."
        ),
        tags=["top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_synthetic_user=True,
                model_id="anthropic/claude-sonnet-5.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                suggested_for_synthetic_user=True,
                model_id="claude-sonnet-5-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Sonnet 5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_sonnet_5,
        friendly_name="Claude 5 Sonnet",
        editorial_notes="Anthropic's previous-generation Sonnet model. Fast and capable.",
        agent_notes=(
            "Description: Anthropic's Sonnet-tier model before the 5.5 generation.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Below Claude Opus 5.\n"
            "Superseded by: Claude Sonnet 5.5, which is faster and stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-sonnet-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_SONNET_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-sonnet-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_SONNET_5_ANTHROPIC_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Sonnet 4.6
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_sonnet_4_6,
        friendly_name="Claude 4.6 Sonnet",
        agent_notes=(
            "Description: A Sonnet model in the 4.x line.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. Below Opus 4.6 in the 4.x generation.\n"
            "Superseded by: Claude Sonnet 5, then Claude Sonnet 5.5."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-sonnet-4.6",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_4_6_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-sonnet-4-6",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_ANTHROPIC_EFFORT_THINKING_LEVELS,
                default_thinking_level="high",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude Sonnet 4.5
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_sonnet_4_5,
        friendly_name="Claude 4.5 Sonnet",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-4.5-sonnet",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-sonnet-4-5-20250929",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_ANTHROPIC_EFFORT_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Claude Sonnet 4
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_sonnet_4,
        friendly_name="Claude 4 Sonnet",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-sonnet-4",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-sonnet-4-20250514",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
        ],
    ),
    # Claude 3.7 Sonnet
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_3_7_sonnet,
        friendly_name="Claude 3.7 Sonnet",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.function_calling,
                model_id="anthropic/claude-3.7-sonnet",
                deprecated=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-3-7-sonnet-20250219",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
        ],
    ),
    # Claude 3.7 Sonnet Thinking
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_3_7_sonnet_thinking,
        friendly_name="Claude 3.7 Sonnet Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-3.7-sonnet:thinking",
                deprecated=True,
                reasoning_capable=True,
                # For reasoning models, we need to use json_instructions with OpenRouter
                structured_output_mode=StructuredOutputMode.json_instructions,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                reasoning_capable=True,
                model_id="claude-3-7-sonnet-20250219",
                deprecated=True,
                anthropic_extended_thinking=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Claude 3.5 Sonnet
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_3_5_sonnet,
        friendly_name="Claude 3.5 Sonnet",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.function_calling,
                model_id="anthropic/claude-3.5-sonnet",
                deprecated=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-3-5-sonnet-20241022",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="claude-3-5-sonnet",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling_weak,
            ),
        ],
    ),
    # Claude 5.5 Haiku
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_haiku_5_5,
        friendly_name="Claude 5.5 Haiku",
        editorial_notes="Anthropic's fastest and lowest-cost Claude model. Good for chat, classification, and lightweight agents.",
        agent_notes=(
            "Description: Anthropic's smallest and fastest model in the 5.5 generation.\n"
            "Lineup: Anthropic's ladder is Haiku < Sonnet < Opus < Fable. A large step down from Claude Sonnet 5.5.\n"
            "Useful for: Subagents, routing, classification and extraction at high volume.\n"
            "Behavior: Reliable tool calls for its size; quality drops on long multi-step reasoning."
        ),
        tags=["current", "recommended", "top_value", "top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_synthetic_user=True,
                model_id="anthropic/claude-haiku-5.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                suggested_for_synthetic_user=True,
                model_id="claude-haiku-5-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                anthropic_summarized_thinking=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Claude 4.5 Haiku
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_4_5_haiku,
        friendly_name="Claude 4.5 Haiku",
        editorial_notes="Claude on a budget. 20% the cost of Claude Opus. Great for easier tasks.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="anthropic/claude-haiku-4.5",
                structured_output_mode=StructuredOutputMode.function_calling,
                openrouter_reasoning_object=True,
                available_thinking_levels=CLAUDE_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="none",
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-haiku-4-5-20251001",
                structured_output_mode=StructuredOutputMode.json_schema,
                temp_top_p_exclusive=True,
                available_thinking_levels=CLAUDE_ANTHROPIC_EFFORT_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Claude 3.5 Haiku
    KilnModel(
        family=ModelFamily.claude,
        name=ModelName.claude_3_5_haiku,
        friendly_name="Claude 3.5 Haiku",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.function_calling,
                model_id="anthropic/claude-3-5-haiku",
                deprecated=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.anthropic,
                model_id="claude-3-5-haiku-20241022",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="claude-3-5-haiku",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling_weak,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_4_carbon,
        friendly_name="Gemini 4 Carbon",
        agent_notes=(
            "Description: Google's Gemini 4 model for long-horizon agentic work in knowledge work, engineering, cybersecurity and scientific reasoning.\n"
            "Lineup: Google's Gemini 4 tiers are Hydrogen for fast everyday execution, Neon to balance depth and efficiency, and Carbon and Argon for deep, long-horizon reasoning. Carbon is based on Gemini 4 Argon and uses more thinking tokens than Argon."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-4-carbon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                litellm_allowed_openai_params=["reasoning_effort"],
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-4-carbon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                # the Gemini API returns no reasoning at low or medium, only at high
                default_thinking_level="high",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-4-carbon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 4 Argon
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_4_argon,
        friendly_name="Gemini 4 Argon",
        agent_notes=(
            "Description: Google's reasoning model at the Pro tier in the Gemini 4 generation.\n"
            "Lineup: Gemini 4 uses element names. Argon is the Pro-level model. Replaced the Gemini 3.x Pro previews.\n"
            "Strengths: Strong multimodal reasoning over charts, video and documents; mixed on long autonomous coding runs.\n"
            "Behavior: Very verbose: uses far more output tokens than GPT-6.1 Sol or Claude Opus 5.5 on the same tasks, so cost per task is high."
        ),
        tags=["current", "recommended", "top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-4-argon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                # lowest level that returns reasoning on OpenRouter
                default_thinking_level="low",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-4-argon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                # the Gemini API returns no reasoning at low or medium, only at high
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-4-argon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 4 Neon
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_4_neon,
        friendly_name="Gemini 4 Neon",
        agent_notes=(
            "Description: Google's mid-tier model in the Gemini 4 generation, adapted from Gemini 4 Carbon, for coding, analytical reasoning and enterprise workflows.\n"
            "Lineup: Google's Gemini 4 tiers are Hydrogen for fast everyday execution, Neon to balance depth and efficiency, and Carbon for the hardest long-horizon projects. Argon is the Pro-level model."
        ),
        tags=["current", "recommended"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-4-neon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_THINKING_LEVELS,
                default_thinking_level="medium",
                litellm_allowed_openai_params=["reasoning_effort"],
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-4-neon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_GEMINI_API_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-4-neon",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_GEMINI_API_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_helium,
        friendly_name="Gemini Helium",
        agent_notes=(
            "Description: Google's high-volume Gemini model for fast everyday coding and agentic work, released as the successor to Gemini 4 Hydrogen.\n"
            "Lineup: Google's Gemini element tiers are Hydrogen and Helium for fast everyday execution, Neon to balance depth and efficiency, and Carbon and Argon for deep, long-horizon reasoning. Replaced Gemini 4 Hydrogen; Google dropped the generation number from the name."
        ),
        tags=["current", "top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-helium",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_GEMINI_API_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_4_hydrogen,
        friendly_name="Gemini 4 Hydrogen",
        agent_notes=(
            "Description: Google's Gemini 4 model for rapid execution in everyday coding and agentic workflows, adapted from Gemini 4 Carbon.\n"
            "Lineup: Google's Gemini 4 tiers are Hydrogen for fast everyday execution, Neon to balance depth and efficiency, and Carbon and Argon for deep, long-horizon reasoning.\n"
            "Superseded by: Gemini Helium, which scores higher on the Artificial Analysis index."
        ),
        tags=["top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-4-hydrogen",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_THINKING_LEVELS,
                default_thinking_level="medium",
                litellm_allowed_openai_params=["reasoning_effort"],
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-4-hydrogen",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_GEMINI_API_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-4-hydrogen",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_4_HYDROGEN_GEMINI_API_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 3.8 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_8_flash,
        friendly_name="Gemini 3.8 Flash",
        featured_rank=12,
        agent_notes=(
            "Description: Google's most capable Flash model in the Gemini 3.8 generation.\n"
            "Lineup: Google's Flash line runs through Gemini versions: 3 < 3.5 < 3.6 < 3.7 < 3.8. A large step below Gemini 4 Argon.\n"
            "Strengths: Strong coding and agentic benchmarks; competitive with models from higher tiers.\n"
            "Behavior: Fast output speed; good at multi-step software engineering tasks."
        ),
        tags=["current", "top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="google/gemini-3.8-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                # 3.8 Flash exposes low/medium/high thinking levels (default medium)
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="gemini-3.8-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="gemini-3.8-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    # Unlike Gemini 3.7 Flash on Vertex, this model's compressed-audio
                    # transcriptions are not blocked by Vertex's content filter: MP3 and
                    # OGG extraction both passed 10/10 runs, so all audio types are enabled.
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 3.7 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_7_flash,
        friendly_name="Gemini 3.7 Flash",
        editorial_notes="Google's latest Flash model. Stronger agentic and multimodal performance at a lower cost than Gemini 3.6 Flash.",
        agent_notes=(
            "Description: Google's Flash model in the Gemini 3.7 generation.\n"
            "Lineup: Below Gemini 3.8 Flash, above Gemini 3.6 Flash in Google's Flash line.\n"
            "Superseded by: Gemini 3.8 Flash, which is stronger at the same Flash pricing."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.7-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                # 3.7 Flash exposes low/medium/high thinking levels (default medium)
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.7-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.7-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="medium",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    # MP3 and OGG excluded: Vertex's content filter stochastically blocks
                    # this model's transcriptions of compressed audio (finish_reason
                    # content_filter; mp3 ~90%, ogg ~50% of requests). WAV is unaffected,
                    # as are all audio types on gemini_api.
                    KilnMimeType.WAV,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 3.6 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_6_flash,
        friendly_name="Gemini 3.6 Flash",
        editorial_notes="Google's latest Flash model. Stronger agentic and multimodal performance at a lower cost than Gemini 3.5 Flash.",
        agent_notes=(
            "Description: Google's Flash model in the Gemini 3.6 generation.\n"
            "Lineup: Below Gemini 3.7 Flash in Google's Flash line.\n"
            "Superseded by: Gemini 3.7 Flash, then Gemini 3.8 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.6-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.6-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.6-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 3.5 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_5_flash,
        friendly_name="Gemini 3.5 Flash",
        agent_notes=(
            "Description: Google's Flash model in the Gemini 3.5 generation.\n"
            "Lineup: Below Gemini 3.6 Flash in Google's Flash line.\n"
            "Superseded by: Gemini 3.6 Flash, then Gemini 3.8 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.5-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.5-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.5-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 3.5 Flash Lite
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_5_flash_lite,
        friendly_name="Gemini 3.5 Flash Lite",
        agent_notes=(
            "Description: Google's budget Flash Lite model in the Gemini 3.5 generation.\n"
            "Lineup: Flash Lite sits below Flash in Google's lineup. Gemini 3.5 Flash Lite replaced 3.1 Flash Lite.\n"
            "Useful for: High-volume lightweight tasks where speed matters more than peak quality."
        ),
        tags=["current", "top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.5-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.5-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.5-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Gemini 3.1 Pro Preview
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_1_pro_preview,
        friendly_name="Gemini 3.1 Pro Preview",
        editorial_notes="Google's state-of-the-art model. Great for tough problems.",
        agent_notes=(
            "Description: Google's Pro-level preview in the Gemini 3.1 generation.\n"
            "Lineup: Pro sits above Flash in Google's lineup. This was a preview of the Pro tier.\n"
            "Superseded by: Gemini 4 Argon, Google's production Pro-level model."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.1-pro-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.1-pro-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                max_parallel_requests=2,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.1-pro-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Gemini 3.1 Flash Lite
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_1_flash_lite,
        friendly_name="Gemini 3.1 Flash Lite",
        agent_notes=(
            "Description: Google's Flash Lite model in the Gemini 3.1 generation.\n"
            "Lineup: Flash Lite is the budget tier below Flash. Below Gemini 3.5 Flash Lite.\n"
            "Superseded by: Gemini 3.5 Flash Lite, which is stronger at the Flash Lite level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.1-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.1-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.1-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Gemini 3.1 Flash Lite Preview
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_1_flash_lite_preview,
        friendly_name="Gemini 3.1 Flash Lite Preview",
        agent_notes=(
            "Description: Preview of the Gemini 3.1 Flash Lite model.\n"
            "Lineup: An early preview, superseded by the GA Flash Lite models.\n"
            "Superseded by: Gemini 3.1 Flash Lite, then Gemini 3.5 Flash Lite."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3.1-flash-lite-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3.1-flash-lite-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3.1-flash-lite-preview",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Gemini 3 Pro Preview
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_pro_preview,
        friendly_name="Gemini 3 Pro Preview",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3-pro-preview",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3-pro-preview",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
                max_parallel_requests=2,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3-pro-preview",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_PRO_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Gemini 3 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_3_flash,
        friendly_name="Gemini 3 Flash",
        editorial_notes="Google's faster and cheaper model. 25% the cost of Gemini 3 Pro.",
        agent_notes=(
            "Description: Google's Flash model in the early Gemini 3 generation.\n"
            "Lineup: The first Gemini 3 Flash, below later 3.x Flash models.\n"
            "Superseded by: Gemini 3.5 Flash, then Gemini 3.8 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-3-flash-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-3-flash-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-3-flash-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                # while the model is capable of reasoning, it doesn't always return it in the response
                # reasoning_capable=True,
                gemini_reasoning_enabled=True,
                available_thinking_levels=GEMINI_3_FLASH_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # Gemini 2.5 Pro
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_2_5_pro,
        friendly_name="Gemini 2.5 Pro",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-2.5-pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-2.5-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                reasoning_capable=True,
                gemini_reasoning_enabled=True,
                max_parallel_requests=2,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-2.5-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                gemini_reasoning_enabled=True,
            ),
        ],
    ),
    # Gemini 2.5 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_2_5_flash,
        friendly_name="Gemini 2.5 Flash",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-2.5-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-2.5-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-2.5-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
            ),
        ],
    ),
    # Gemini 2.5 Flash Lite
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_2_5_flash_lite,
        friendly_name="Gemini 2.5 Flash Lite",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-2.5-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=False,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                gemini_reasoning_enabled=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-2.5-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_doc_extraction=True,
                suggested_for_doc_extraction=False,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-2.5-flash-lite",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
            ),
        ],
    ),
    # Gemini 2.0 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_2_0_flash,
        friendly_name="Gemini 2.0 Flash",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-2.0-flash-001",
                deprecated=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-2.0-flash",
                deprecated=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-2.0-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                provider_finetune_id="gemini-2.0-flash-001",
            ),
        ],
    ),
    # Gemini 2.0 Flash Lite
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_2_0_flash_lite,
        friendly_name="Gemini 2.0 Flash Lite",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-2.0-flash-lite-001",
                deprecated=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-2.0-flash-lite",
                deprecated=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-2.0-flash-lite",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                provider_finetune_id="gemini-2.0-flash-lite-001",
            ),
        ],
    ),
    # Gemini 1.5 Pro
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_1_5_pro,
        friendly_name="Gemini 1.5 Pro",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-pro-1.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-1.5-pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-1.5-pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
        ],
    ),
    # Gemini 1.5 Flash
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_1_5_flash,
        friendly_name="Gemini 1.5 Flash",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-flash-1.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-1.5-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="gemini-1.5-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
        ],
    ),
    # Gemini 1.5 Flash 8B
    KilnModel(
        family=ModelFamily.gemini,
        name=ModelName.gemini_1_5_flash_8b,
        friendly_name="Gemini 1.5 Flash 8B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemini-flash-1.5-8b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemini-1.5-flash-8b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
            ),
        ],
    ),
    # Nemotron 3.5 Super VL
    KilnModel(
        family=ModelFamily.nemotron,
        name=ModelName.nemotron_3p5_super_vl,
        friendly_name="Nemotron 3.5 Super VL",
        editorial_notes="NVIDIA's open multimodal MoE model (120B total, 12B active) with configurable reasoning. Takes text, images and video, with a 1M-token context.",
        agent_notes=(
            "Description: NVIDIA's open-weight multimodal model in the Nemotron 3.5 generation.\n"
            "Lineup: Nemotron's ladder is Nano < Super < Ultra. Super VL replaced Nemotron 3 Super.\n"
            "Strengths: Strong coding and agentic benchmarks with vision support."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="nvidia/nemotron-3.5-super-vl",
                structured_output_mode=StructuredOutputMode.json_instructions,
                require_openrouter_reasoning=True,
                supports_data_gen=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="nvidia/NVIDIA-Nemotron-3.5-Super-VL",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # Nemotron 3.5 Lightning
    KilnModel(
        family=ModelFamily.nemotron,
        name=ModelName.nemotron_3p5_lightning,
        friendly_name="Nemotron 3.5 Lightning",
        agent_notes=(
            "Description: NVIDIA's speed-optimized open-weight MoE in the 3.5 generation.\n"
            "Lineup: Lightning is Nemotron's speed tier, parallel to Super and Ultra.\n"
            "Deployment: MoE with 30B total and 3B active parameters; fast inference."
        ),
        tags=["current", "top_fast", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="nvidia/nemotron-3.5-lightning",
                structured_output_mode=StructuredOutputMode.json_schema,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/nemotron-lightning-3p5-30b-a3b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
            # Together AI does not host Nemotron 3.5 Lightning. The /v1/models
            # listing has the Nemotron 3 family only. Omitted until Together
            # adds it.
        ],
    ),
    # Nemotron 3 Ultra
    KilnModel(
        family=ModelFamily.nemotron,
        name=ModelName.nemotron_3_ultra,
        friendly_name="Nemotron 3 Ultra",
        agent_notes=(
            "Description: NVIDIA's largest open-weight model in the Nemotron 3 generation.\n"
            "Lineup: Nemotron's ladder is Nano < Super < Ultra. Ultra is the top tier.\n"
            "Strengths: Strong at coding with high SWE-bench scores.\n"
            "Deployment: MoE with 550B total and 55B active parameters."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="nvidia/nemotron-3-ultra-550b-a55b",
                structured_output_mode=StructuredOutputMode.json_schema,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/nemotron-3-ultra-nvfp4",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="nvidia/nemotron-3-ultra-550b-a55b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
        ],
    ),
    # Nemotron 3 Super
    KilnModel(
        family=ModelFamily.nemotron,
        name=ModelName.nemotron_3_super,
        friendly_name="Nemotron 3 Super",
        agent_notes=(
            "Description: NVIDIA's mid-tier open-weight MoE in the Nemotron 3 generation.\n"
            "Lineup: Nemotron's ladder is Nano < Super < Ultra. Super sits between Nano and Ultra.\n"
            "Superseded by: Nemotron 3.5 Super VL, which adds vision and improves quality.\n"
            "Deployment: MoE with 120B total and 12B active parameters."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="nvidia/nemotron-3-super-120b-a12b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="nemotron-3-super",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/nvidia/nemotron-3-120b-a12b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Nemotron 3 Nano
    KilnModel(
        family=ModelFamily.nemotron,
        name=ModelName.nemotron_3_nano,
        friendly_name="Nemotron 3 Nano",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="nvidia/nemotron-3-nano-30b-a3b:free",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="nemotron-3-nano",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                ollama_model_aliases=["nemotron-3-nano:30b"],
            ),
        ],
    ),
    # Nemotron 70B
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.nemotron_70b,
        friendly_name="Nemotron 70B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="nvidia/llama-3.1-nemotron-70b-instruct",
                deprecated=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # Llama 4 Maverick Basic
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_4_maverick,
        friendly_name="Llama 4 Maverick",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta-llama/llama-4-maverick",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/llama4-maverick-instruct-basic",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Llama-4-Maverick-17B-128E-Instruct-FP8",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="llama-4-maverick-17b-128e-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="llama4:128x17b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Llama 4 Scout Basic
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_4_scout,
        friendly_name="Llama 4 Scout",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta-llama/llama-4-scout",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/llama4-scout-instruct-basic",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Llama-4-Scout-17B-16E-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="llama-4-scout-17b-16e-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="llama4:16x17b",
                ollama_model_aliases=["llama4"],
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Llama 3.3 70B
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_3_70b,
        friendly_name="Llama 3.3 70B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta-llama/llama-3.3-70b-instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                # Openrouter not working with json_schema or tools. JSON_schema sometimes works so force that, but not consistently so still not recommended.
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                supports_structured_output=True,
                supports_data_gen=True,
                model_id="llama-3.3-70b-versatile",
                deprecated=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="llama3.3",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                # Tool calling forces schema -- fireworks doesn't support json_schema, just json_mode
                structured_output_mode=StructuredOutputMode.function_calling_weak,
                model_id="accounts/fireworks/models/llama-v3p3-70b-instruct",
                deprecated=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.vertex,
                model_id="meta/llama-3.3-70b-instruct-maas",
                deprecated=True,
                # Doesn't work yet; needs debugging
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Llama-3.3-70B-Instruct-Turbo",
                structured_output_mode=StructuredOutputMode.function_calling_weak,
                # Tools work. Probably constrained decode? Nice
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="ai/llama3.3:70B-Q4_K_M",
                supports_function_calling=False,
            ),
            # Featherless provider omitted: meta-llama/Llama-3.3-70B-Instruct is
            # gated (HTTP 403 model_gated_needs_oauth), requiring each user to link
            # a HuggingFace org to their Featherless account. All 20 official
            # meta-llama repos on Featherless are gated, so no Llama variant works
            # here out of the box.
        ],
    ),
    # Llama 3.2 90B
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_2_90b,
        friendly_name="Llama 3.2 90B (Vision)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="meta-llama/llama-3.2-90b-vision-instruct",
                deprecated=True,
                supports_function_calling=False,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="llama3.2-vision:90b",
                ollama_model_aliases=["llama3.2-vision:90b"],
                supports_function_calling=False,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                # no longer available via serverless
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Llama-3.2-90B-Vision-Instruct-Turbo",
                deprecated=True,
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Llama 3.2 11B
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_2_11b,
        friendly_name="Llama 3.2 11B (Vision)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                # Best mode, but fails to often to enable without warning
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="meta-llama/llama-3.2-11b-vision-instruct",
                deprecated=True,
                supports_function_calling=False,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="llama3.2-vision",
                ollama_model_aliases=["llama3.2-vision:11b"],
                supports_function_calling=False,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                # no longer available via serverless
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Llama-3.2-11B-Vision-Instruct-Turbo",
                deprecated=True,
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,  # weird 3b works and 11b doesn't but... vision?
            ),
        ],
    ),
    # Llama 3.2 3B
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_2_3b,
        friendly_name="Llama 3.2 3B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_structured_output=False,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="meta-llama/llama-3.2-3b-instruct",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_data_gen=False,
                model_id="llama3.2",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Llama-3.2-3B-Instruct-Turbo",
                deprecated=True,
                supports_structured_output=False,
                supports_data_gen=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/llama3.2:3B-Q4_K_M",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Llama 3.2 1B
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_2_1b,
        friendly_name="Llama 3.2 1B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_structured_output=False,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="meta-llama/llama-3.2-1b-instruct",
                deprecated=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="llama3.2:1b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="ai/llama3.2:1B-F16",
                supports_function_calling=False,
            ),
        ],
    ),
    # Llama 3.1 405b
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_1_405b,
        friendly_name="Llama 3.1 405B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.amazon_bedrock,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                model_id="meta.llama3-1-405b-instruct-v1:0",
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="llama3.1:405b",
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.function_calling,
                model_id="meta-llama/llama-3.1-405b-instruct",
                deprecated=True,
                supports_function_calling=False,  # Not reliable
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                # No finetune support. https://docs.fireworks.ai/fine-tuning/fine-tuning-models
                structured_output_mode=StructuredOutputMode.function_calling_weak,
                model_id="accounts/fireworks/models/llama-v3p1-405b-instruct",
                deprecated=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Meta-Llama-3.1-405B-Instruct-Turbo",
                deprecated=True,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.function_calling_weak,
            ),
        ],
    ),
    # Llama 3.1 70b
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_1_70b,
        friendly_name="Llama 3.1 70B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.amazon_bedrock,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                model_id="meta.llama3-1-70b-instruct-v1:0",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="meta-llama/llama-3.1-70b-instruct",
                supports_logprobs=True,
                logprobs_openrouter_options=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="llama3.1:70b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                # Tool calling forces schema -- fireworks doesn't support json_schema, just json_mode
                structured_output_mode=StructuredOutputMode.function_calling_weak,
                model_id="accounts/fireworks/models/llama-v3p1-70b-instruct",
                deprecated=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Meta-Llama-3.1-70B-Instruct-Turbo",
                deprecated=True,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.function_calling_weak,
                provider_finetune_id="meta-llama/Meta-Llama-3.1-70B-Instruct-Reference",
            ),
        ],
    ),
    # Llama 3.1-8b
    KilnModel(
        family=ModelFamily.llama,
        name=ModelName.llama_3_1_8b,
        friendly_name="Llama 3.1 8B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="llama-3.1-8b-instant",
                deprecated=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.amazon_bedrock,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_structured_output=False,
                model_id="meta.llama3-1-8b-instruct-v1:0",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="llama3.1:8b",
                ollama_model_aliases=["llama3.1"],  # 8b is default
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.function_calling,
                model_id="meta-llama/llama-3.1-8b-instruct",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                # JSON mode not ideal (no schema), but tool calling doesn't work on 8b
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=False,
                model_id="accounts/fireworks/models/llama-v3p1-8b-instruct",
                deprecated=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo",
                deprecated=True,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.function_calling_weak,
                provider_finetune_id="meta-llama/Meta-Llama-3.1-8B-Instruct-Reference",
                # Constrained decode? They make function calling work when no one else does!
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="llama3.1-8b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="ai/llama3.1:8B-Q4_K_M",
                supports_function_calling=False,
            ),
        ],
    ),
    # Muse Wonder 1.0
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_wonder_1_0,
        friendly_name="Muse Wonder 1.0",
        editorial_notes="Meta's frontier Muse reasoning model, above Muse Spark. Accepts text, images, video, audio and PDFs, with a 1M-token context.",
        agent_notes=(
            "Description: Meta's most capable model in the Muse family.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Wonder is the top tier."
        ),
        tags=["current", "top_writing"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-wonder",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents (html and csv excluded, as on the Muse Spark entries)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio (ogg returns 400 unsupported file type)
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Muse Spark Open
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_spark_open,
        friendly_name="Muse Spark Open",
        editorial_notes="Meta's open-weights Muse reasoning model (816B MoE, 42B active), tuned for coding and agentic work. Text and image input, 1M-token context.",
        agent_notes=(
            "Description: Open-weight version of Muse Spark.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Spark Open has open weights.\n"
            "Deployment: MoE with 816B total and 42B active parameters."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-spark-open",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=MUSE_SPARK_OPEN_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_function_calling=True,
                supports_data_gen=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents (html and csv excluded, as on the Muse Spark entries)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/muse-spark-open",
                structured_output_mode=StructuredOutputMode.json_schema,
                # Not in LiteLLM's bundled model map, so it would drop reasoning_effort
                litellm_allowed_openai_params=["reasoning_effort"],
                available_thinking_levels=MUSE_SPARK_OPEN_FIREWORKS_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-models/Muse-Spark-Open-816B-A42B",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=MUSE_SPARK_OPEN_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_data_gen=True,
            ),
        ],
    ),
    # Muse Spark 1.2
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_spark_1_2,
        friendly_name="Muse Spark 1.2",
        agent_notes=(
            "Description: Meta's Spark-tier closed model in the Muse family.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Replaced Muse Spark 1.1."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-spark-1.2",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents (Meta backend 400s on html/csv uploads, so excluded)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Muse Spark 1.1
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_spark_1_1,
        friendly_name="Muse Spark 1.1",
        agent_notes=(
            "Description: An earlier Spark-tier model in the Muse family.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder.\n"
            "Superseded by: Muse Spark 1.2, which improved on the Spark tier."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-spark-1.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.CSV,
                    KilnMimeType.TXT,
                    KilnMimeType.HTML,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_glimmer_1_5,
        friendly_name="Muse Glimmer 1.5",
        agent_notes=(
            "Description: Meta's 30B Glimmer model in the Muse family, built for local coding and multi-step agent workflows.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Replaced Muse Glimmer 30B at the Glimmer tier.\n"
            "Deployment: Dense 30B; runs on a single consumer GPU."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-glimmer-1.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=MUSE_SPARK_OPEN_THINKING_LEVELS,
                default_thinking_level="medium",
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="meta-models/Muse-Glimmer-1.5-30B",
                structured_output_mode=StructuredOutputMode.json_instructions,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
            ),
        ],
    ),
    # Muse Glimmer 30B — dense 30B model distilled from Muse Spark
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_glimmer_30b,
        friendly_name="Muse Glimmer 30B",
        agent_notes=(
            "Description: Meta's 30B open-weight model in the Muse family.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Glimmer is the small open tier.\n"
            "Superseded by: Muse Glimmer 1.5, the next Glimmer release, which scores far higher on the Artificial Analysis index.\n"
            "Deployment: Dense 30B, suitable for self-hosted work."
        ),
        tags=["top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-glimmer-30b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents (html and csv excluded, as on the Muse Spark entries)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="meta-models/Muse-Glimmer-30B",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="meta-models/Muse-Glimmer-30B",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
        ],
    ),
    # Muse Ember 1.1
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_ember_1_1,
        friendly_name="Muse Ember 1.1",
        editorial_notes="Meta's lightweight Muse reasoning model, successor to Muse Ember, built for high-volume coding and agent work. 1M-token context.",
        agent_notes=(
            "Description: A lightweight execution model from Meta in the Muse family, for high-volume coding and agent work.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Ember 1.1 replaced Muse Ember at the entry tier."
        ),
        tags=["current", "recommended", "top_value"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-ember-1.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=MUSE_EMBER_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="max",
                supports_function_calling=True,
                supports_data_gen=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents (html and csv excluded, as on the Muse Spark entries)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio (ogg excluded, as on Muse Wonder)
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Muse Ember
    KilnModel(
        family=ModelFamily.muse,
        name=ModelName.muse_ember,
        friendly_name="Muse Ember",
        editorial_notes="The first Muse Ember release: Meta's entry-tier Muse reasoning model, built for high-volume agent work such as tool calls and routing. 1M-token context.",
        agent_notes=(
            "Description: The first Muse Ember release, Meta's entry-tier model in the Muse family.\n"
            "Lineup: Meta's Muse ladder is Ember < Glimmer < Spark < Wonder. Ember is the entry tier.\n"
            "Superseded by: Muse Ember 1.1, the next Ember release.\n"
            "Useful for: High-volume lightweight tasks."
        ),
        tags=["top_value", "top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="meta/muse-ember",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=MUSE_EMBER_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="max",
                supports_function_calling=True,
                supports_data_gen=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents (html and csv excluded, as on the Muse Spark entries)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # audio (ogg excluded, as on Muse Wonder)
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_5_flash,
        friendly_name="Mistral 5 Flash",
        agent_notes=(
            "Description: Mistral's larger reasoning model in the Mistral 5 generation, for reasoning, coding and agentic work.\n"
            "Lineup: Mistral 5 uses Nano < Flash. Flash is the larger model, above Mistral 5 Nano. A new line beside the Ministral, Small, Medium and Large ladder.\n"
            "Deployment: MoE with 422B total and 24B active parameters."
        ),
        tags=["current"],
        providers=[
            # Reasoning is mandatory on OpenRouter (no Off level). LiteLLM rewrites
            # reasoning_effort="max" for OpenRouter, so the effort goes in the
            # reasoning object.
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-5-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_5_nano,
        friendly_name="Mistral 5 Nano",
        agent_notes=(
            "Description: Mistral's compact reasoning model in the Mistral 5 generation, for latency-sensitive reasoning, coding and agentic work.\n"
            "Lineup: Mistral 5 uses Nano < Flash. Nano is the smaller model, below Mistral 5 Flash. A new line beside the Ministral, Small, Medium and Large ladder.\n"
            "Deployment: MoE with 95B total and 7B active parameters; runs on a single GPU."
        ),
        tags=["current", "top_value"],
        providers=[
            # Reasoning is mandatory on OpenRouter (no Off level). LiteLLM rewrites
            # reasoning_effort="max" for OpenRouter, so the effort goes in the
            # reasoning object.
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-5-nano",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Mistral Large 4
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_large_4,
        friendly_name="Mistral Large 4",
        agent_notes=(
            "Description: Mistral's open-weight flagship of the Large 4 generation.\n"
            "Lineup: Mistral's ladder is Ministral < Small < Medium < Large. Replaced Mistral Large 3.\n"
            "Useful for: Teams that need an open-weight European model.\n"
            "Strengths: Strong at coding and terminal tasks."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-large-4-0",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Mistral Large 2512
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_3_large_2512,
        friendly_name="Mistral Large 3 2512",
        agent_notes=(
            "Description: Mistral's Large model in the version 3 generation.\n"
            "Lineup: Mistral's ladder is Ministral < Small < Medium < Large. Below Mistral Large 4.\n"
            "Superseded by: Mistral Large 4, which is stronger across benchmarks."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-large-2512",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/mistral-large-3-fp8",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Mistral Large
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_large,
        friendly_name="Mistral Large",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.amazon_bedrock,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="mistral.mistral-large-2407-v1:0",
                uncensored=True,
                suggested_for_uncensored_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="mistralai/mistral-large",
                deprecated=True,
                uncensored=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="mistral-large",
                uncensored=True,
                suggested_for_uncensored_data_gen=True,
            ),
        ],
    ),
    # Mistral Medium 3.5
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_medium_3_5,
        friendly_name="Mistral Medium 3.5",
        agent_notes=(
            "Description: Mistral's mid-tier model in the Medium 3.5 generation.\n"
            "Lineup: Mistral's ladder is Ministral < Small < Medium < Large. Medium sits between Small and Large."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-medium-3-5",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Mistral Medium 3.1
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_medium_3_1,
        friendly_name="Mistral Medium 3.1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-medium-3.1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Magistral Medium (Thinking)
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.magistral_medium_thinking,
        friendly_name="Magistral Medium (Thinking)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/magistral-medium-2506:thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                # Thinking tokens are hidden by Mistral so not "reasoning" from Kiln API POV
            ),
        ],
    ),
    # Magistral Medium (No Thinking)
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.magistral_medium,
        friendly_name="Magistral Medium (No Thinking)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/magistral-medium-2506",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Mistral Small Creative
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_small_creative,
        friendly_name="Mistral Small Creative",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-small-creative",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
        ],
    ),
    # Mistral Small 4
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_small_4,
        friendly_name="Mistral Small 4",
        agent_notes=(
            "Description: Mistral's efficient model in the Small 4 generation.\n"
            "Lineup: Mistral's ladder is Ministral < Small < Medium < Large. Small sits between Ministral and Medium.\n"
            "Useful for: High-volume tasks where Ministral models are too small."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-small-2603",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Mistral Small 3
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_small_3,
        friendly_name="Mistral Small 3",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="mistralai/mistral-small-24b-instruct-2501",
                uncensored=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="mistral-small:24b",
                uncensored=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="mistralai/Mistral-Small-24B-Instruct-2501",
                structured_output_mode=StructuredOutputMode.json_instructions,
                uncensored=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # Ministral 3 14B 2512
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.ministral_3_14b_2512,
        friendly_name="Ministral 3 14B 2512",
        agent_notes=(
            "Description: Mistral's 14B parameter model for on-device or budget work.\n"
            "Lineup: Ministral sizes are 3B < 8B < 14B. The largest Ministral.\n"
            "Deployment: Dense 14B, runs on consumer GPUs."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/ministral-14b-2512",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="mistralai/Ministral-3-14B-Instruct-2512",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_function_calling=False,
            ),
        ],
    ),
    # Ministral 3 8B 2512
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.ministral_3_8b_2512,
        friendly_name="Ministral 3 8B 2512",
        agent_notes=(
            "Description: Mistral's 8B parameter model for lightweight tasks.\n"
            "Lineup: Ministral sizes are 3B < 8B < 14B.\n"
            "Deployment: Dense 8B, runs on consumer hardware."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/ministral-8b-2512",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Ministral 3 3B 2512
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.ministral_3_3b_2512,
        friendly_name="Ministral 3 3B 2512",
        agent_notes=(
            "Description: The smallest Ministral at 3B parameters.\n"
            "Lineup: Ministral sizes are 3B < 8B < 14B. The entry tier.\n"
            "Useful for: Simple classification, routing, or extraction on constrained hardware.\n"
            "Deployment: Dense 3B, runs on phones and low-end hardware."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/ministral-3b-2512",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Mistral Nemo
    KilnModel(
        family=ModelFamily.mistral,
        name=ModelName.mistral_nemo,
        friendly_name="Mistral Nemo",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mistral-nemo",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_function_calling=False,  # Not reliable
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/mistral-nemo:12B-Q4_K_M",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Phi 4
    KilnModel(
        family=ModelFamily.phi,
        name=ModelName.phi_4,
        friendly_name="Phi 4 - 14B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="phi4",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                # JSON mode not consistent enough to enable in UI
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=False,
                model_id="microsoft/phi-4",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                structured_output_mode=StructuredOutputMode.json_schema,
                model_id="ai/phi4:14B-Q4_K_M",
                supports_function_calling=False,
            ),
            # Featherless provider omitted: phi-4 wraps its JSON in prose and
            # markdown fences, and Featherless can't constrain it -- LiteLLM's
            # featherless_ai provider rejects response_format entirely, so the
            # json_instruction_and_object / json_schema modes aren't available.
            # llm_as_judge and structured-output COT fail persistently as a result.
        ],
    ),
    # Phi 4 5.6B
    KilnModel(
        family=ModelFamily.phi,
        name=ModelName.phi_4_5p6b,
        friendly_name="Phi 4 - 5.6B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="microsoft/phi-4-multimodal-instruct",
                deprecated=True,
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Phi 4 Mini
    KilnModel(
        family=ModelFamily.phi,
        name=ModelName.phi_4_mini,
        friendly_name="Phi 4 Mini - 3.8B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="phi4-mini",
                supports_function_calling=False,
            ),
        ],
    ),
    # Phi 3.5
    KilnModel(
        family=ModelFamily.phi,
        name=ModelName.phi_3_5,
        friendly_name="Phi 3.5",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="phi3.5",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="microsoft/phi-3.5-mini-128k-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 4 31B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_4_31b,
        friendly_name="Gemma 4 31B",
        agent_notes=(
            "Description: The largest dense model in Google's Gemma 4 open-weight line.\n"
            "Lineup: Gemma is Google's open-weight line, separate from Gemini. Gemma 4 sizes include 27B MoE and 31B dense.\n"
            "Strengths: Strong reasoning and coding for its size; competitive with much larger models on Arena and coding benchmarks.\n"
            "Deployment: Dense 31B, fits on a single consumer GPU with quantization."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma4:31b",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemma-4-31b-it",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                openrouter_reasoning_object=True,
                available_thinking_levels=GEMMA_4_THINKING_LEVELS,
                default_thinking_level="none",
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemma-4-31b-it",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                max_parallel_requests=2,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="google/gemma-4-31B-it",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Gemma 4 27B (26B A4B MoE)
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_4_27b,
        friendly_name="Gemma 4 27B",
        agent_notes=(
            "Description: A MoE model in Google's Gemma 4 open-weight line.\n"
            "Lineup: Gemma is Google's open-weight line. The 27B MoE has fewer active parameters than the 31B dense model.\n"
            "Useful for: Self-hosted work where throughput matters more than peak quality.\n"
            "Deployment: MoE architecture gives high throughput at moderate memory cost."
        ),
        tags=["current", "top_open", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma4:26b",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemma-4-26b-a4b-it",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                openrouter_reasoning_object=True,
                available_thinking_levels=GEMMA_4_THINKING_LEVELS,
                default_thinking_level="none",
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemma-4-26b-a4b-it",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                max_parallel_requests=2,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/google/gemma-4-26b-a4b-it",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Gemma 4 E4B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_4_e4b,
        friendly_name="Gemma 4 4B",
        agent_notes=(
            "Description: A small open-weight model in Google's Gemma 4 generation.\n"
            "Lineup: Gemma 4 sizes are 2B < 4B < 27B MoE < 31B dense. Gemma is Google's open-weight line, separate from Gemini.\n"
            "Useful for: Local agents on laptops where the 2B is too limited.\n"
            "Deployment: Dense 4B, runs on consumer laptops and tablets."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma4:e4b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 4 E2B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_4_e2b,
        friendly_name="Gemma 4 2B",
        agent_notes=(
            "Description: The smallest open-weight model in Google's Gemma 4 generation.\n"
            "Lineup: Gemma 4 sizes are 2B < 4B < 27B MoE < 31B dense. Gemma is Google's open-weight line, separate from Gemini.\n"
            "Useful for: Local or on-device agents, when data must stay on the machine.\n"
            "Behavior: Follows simple instructions well; unreliable at multi-step tool use.\n"
            "Deployment: Runs on consumer laptops and high-end phones."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma4:e2b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3n 4B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3n_4b,
        friendly_name="Gemma 3n 4B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="google/gemma-3n-e4b-it",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma3n:e4b",
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemma-3n-e4b-it",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/gemma3n:4B-Q4_K_M",
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3n 2B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3n_2b,
        friendly_name="Gemma 3n 2B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma3n:e2b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.gemini_api,
                model_id="gemma-3n-e2b-it",
                deprecated=True,
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3 27B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3_27b,
        friendly_name="Gemma 3 27B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma3:27b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="google/gemma-3-27b-it",
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3 12B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3_12b,
        friendly_name="Gemma 3 12B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma3:12b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="google/gemma-3-12b-it",
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3 4B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3_4b,
        friendly_name="Gemma 3 4B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma3:4b",
                ollama_model_aliases=["gemma3"],
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="google/gemma-3-4b-it",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/gemma3:4B-Q4_K_M",
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3 1B
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3_1b,
        friendly_name="Gemma 3 1B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="gemma3:1b",
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/gemma3:1B-F16",
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 3 270M
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_3_0p27b,
        friendly_name="Gemma 3 270M",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/gemma3:270M-F16",
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            )
        ],
    ),
    # Gemma 2 27b
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_2_27b,
        friendly_name="Gemma 2 27B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_data_gen=False,
                model_id="gemma2:27b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=False,
                model_id="google/gemma-2-27b-it",
                supports_function_calling=False,
            ),
        ],
    ),
    # Gemma 2 9b
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_2_9b,
        friendly_name="Gemma 2 9B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_data_gen=False,
                model_id="gemma2:9b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                # Best mode, but fails to often to enable without warning
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="google/gemma-2-9b-it",
                deprecated=True,
                supports_function_calling=False,
            ),
            # fireworks AI errors - not allowing system role. Exclude until resolved.
        ],
    ),
    # Gemma 2 2.6b
    KilnModel(
        family=ModelFamily.gemma,
        name=ModelName.gemma_2_2b,
        friendly_name="Gemma 2 2B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_data_gen=False,
                model_id="gemma2:2b",
                supports_function_calling=False,
            ),
        ],
    ),
    # Mixtral 8x7B
    KilnModel(
        family=ModelFamily.mixtral,
        name=ModelName.mixtral_8x7b,
        friendly_name="Mixtral 8x7B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="mistralai/mixtral-8x7b-instruct",
                deprecated=True,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="mixtral",
                supports_function_calling=False,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_1_flash_1214,
        friendly_name="DeepSeek V4.1 Flash 1214",
        editorial_notes="December 14, 2026 snapshot of DeepSeek V4.1 Flash. 1M context, configurable reasoning, and native image input.",
        agent_notes=(
            "Description: The 1214 snapshot of DeepSeek V4.1 Flash, an update for coding agents and computer use.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. The 1214 snapshot replaced DeepSeek V4.1 Flash 1017.\n"
            "Same weights: DeepSeek V4.1 Flash 1214 Fast is a faster hosted version."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-v4.1-flash-1214",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v4p1-flash-1214",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash-1214",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash-1214",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/deepseek-ai/deepseek-v4.1-flash-1214",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=DEEPSEEK_V4_1_FLASH_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="high",
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_1_flash_1214_fast,
        friendly_name="DeepSeek V4.1 Flash 1214 Fast",
        editorial_notes="Faster hosted version of DeepSeek V4.1 Flash 1214 on Together AI, at a higher price. Same 1M context and image input.",
        agent_notes=(
            "Description: Speed-optimized serving of DeepSeek V4.1 Flash 1214.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. 1214 Fast is a throughput variant of the V4.1 Flash 1214 snapshot. Replaced DeepSeek V4.1 Flash 1017 Fast.\n"
            "Same weights: DeepSeek V4.1 Flash 1214 is the standard version; DeepSeek V4.1 Flash 1214 Fast is a faster hosted version."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash-1214-fast",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # DeepSeek V4.1 Flash 1017
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_1_flash_1017,
        friendly_name="DeepSeek V4.1 Flash 1017",
        editorial_notes="October 17, 2026 snapshot of DeepSeek V4.1 Flash. 1M context, configurable reasoning, and native image input.",
        agent_notes=(
            "Description: October 2026 snapshot of DeepSeek V4.1 Flash with updated weights.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. The 1017 snapshot is newer than the plain V4.1 Flash.\n"
            "Superseded by: DeepSeek V4.1 Flash 1214, the newer snapshot.\n"
            "Same weights: DeepSeek V4.1 Flash 1017 Fast is a faster hosted version on Together AI.\n"
            "Strengths: Strong open-weight coding-agent model."
        ),
        tags=["top_value", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-v4.1-flash-1017",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v4p1-flash-1017",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash-1017",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash-1017",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/deepseek-ai/deepseek-v4.1-flash-1017",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=DEEPSEEK_V4_1_FLASH_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="high",
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # DeepSeek V4.1 Flash 1017 Fast — Together AI's faster serving of the 1017 snapshot
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_1_flash_1017_fast,
        friendly_name="DeepSeek V4.1 Flash 1017 Fast",
        editorial_notes="Faster hosted version of DeepSeek V4.1 Flash 1017 on Together AI, at a higher price. Same 1M context and image input.",
        agent_notes=(
            "Description: Speed-optimized serving of DeepSeek V4.1 Flash 1017.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. 1017 Fast is a throughput variant of the V4.1 Flash 1017 snapshot.\n"
            "Superseded by: DeepSeek V4.1 Flash 1214, the newer snapshot, and its faster hosted version DeepSeek V4.1 Flash 1214 Fast.\n"
            "Same weights: DeepSeek V4.1 Flash 1017 is the standard version; DeepSeek V4.1 Flash 1017 Fast is a faster hosted version."
        ),
        tags=["top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash-1017-fast",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # DeepSeek V4.1 Flash
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_1_flash,
        friendly_name="DeepSeek V4.1 Flash",
        featured_rank=11,
        editorial_notes="Latest V4.1 Flash variant. 1M context, configurable reasoning, and adds native image input.",
        agent_notes=(
            "Description: DeepSeek's V4.1 Flash, a strong open-weight coding-agent model.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. V4.1 Flash replaced V4 Flash.\n"
            "Superseded by: DeepSeek V4.1 Flash 1017, the newer snapshot."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="deepseek/deepseek-v4.1-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="accounts/fireworks/models/deepseek-v4p1-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="deepseek-ai/DeepSeek-V4.1-Flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
        ],
    ),
    # DeepSeek V4 Pro 0813
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_pro_0813,
        friendly_name="DeepSeek V4 Pro 0813",
        agent_notes=(
            "Description: August 2026 snapshot of DeepSeek V4 Pro.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. The 0813 snapshot is newer than the plain V4 Pro.\n"
            "Strengths: Strong open-weight MoE flagship for reasoning and coding."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-v4-pro-0813",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4-Pro-0813",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
        ],
    ),
    # DeepSeek V4 Pro
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_pro,
        friendly_name="DeepSeek V4 Pro",
        featured_rank=8,
        editorial_notes="Open source flagship with 1.6T params (49B activated). 1M context, configurable reasoning.",
        agent_notes=(
            "Description: DeepSeek's open-weight MoE flagship in the V4 generation.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. Pro is the top tier.\n"
            "Superseded by: DeepSeek V4 Pro 0813, the newer snapshot.\n"
            "Strengths: Strong at coding, reasoning, and long-context tasks."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="deepseek/deepseek-v4-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DEEPSEEK_V4_PRO_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v4-pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4-Pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="deepseek-ai/DeepSeek-V4-Pro",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="deepseek-ai/DeepSeek-V4-Pro",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/deepseek-ai/deepseek-v4-pro-0813",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=DEEPSEEK_V4_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="high",
            ),
        ],
    ),
    # DeepSeek V4 Flash
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_4_flash,
        friendly_name="DeepSeek V4 Flash",
        editorial_notes="Faster V4 variant with 284B params (13B activated). 1M context, same reasoning capabilities.",
        agent_notes=(
            "Description: DeepSeek's Flash model in the V4 generation.\n"
            "Lineup: DeepSeek's ladder is Flash < Pro. Below V4.1 Flash.\n"
            "Superseded by: DeepSeek V4.1 Flash, which is stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_synthetic_user=True,
                model_id="deepseek/deepseek-v4-flash-0731",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v4-flash-0731",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V4-Flash-0731",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/deepseek-ai/deepseek-v4-flash-0731",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=DEEPSEEK_V4_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="high",
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                suggested_for_synthetic_user=True,
                model_id="deepseek-ai/DeepSeek-V4-Flash-0731",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek 3.2
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_3_2,
        friendly_name="DeepSeek 3.2",
        editorial_notes="Open and powerful. A fraction of the cost of other large models.",
        agent_notes=(
            "Description: A solid MoE coding model in the DeepSeek V3 generation.\n"
            "Lineup: Below DeepSeek V4 Flash in DeepSeek's progression.\n"
            "Superseded by: DeepSeek V4 Flash, then V4.1 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-v3.2",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v3p2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/deepseek-ai/DeepSeek-V3.2",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="deepseek-ai/DeepSeek-V3.2",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # DeepSeek 3.1 Terminus
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_3_1_terminus,
        friendly_name="DeepSeek 3.1 Terminus",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-v3.1-terminus:exacto",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v3p1-terminus",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                # the model page states it supports function calling, but our test fails
                # for this particular provider
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek 3.1
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_3_1,
        friendly_name="DeepSeek 3.1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-chat-v3.1",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v3p1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/deepseek-ai/DeepSeek-V3.1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="deepseek-ai/DeepSeek-V3.1",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # DeepSeek R1 0528
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_0528,
        friendly_name="DeepSeek R1 0528",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-r1-0528",
                parser=ModelParserID.r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-r1-0528",
                deprecated=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-R1",  # Note: Together remapped the R1 endpoint to this 0528 model
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/deepseek-ai/DeepSeek-R1",
                parser=ModelParserID.optional_r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek R1 0528 Distill Qwen 3 8B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_0528_distill_qwen3_8b,
        friendly_name="DeepSeek R1 0528 Distill Qwen 3 8B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-r1-0528-qwen3-8b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="deepseek-ai/DeepSeek-R1-0528-Qwen3-8B",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek 3
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_3,
        friendly_name="DeepSeek V3",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-chat",
                structured_output_mode=StructuredOutputMode.function_calling,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-v3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_structured_output=True,
                supports_data_gen=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-V3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/deepseek-ai/DeepSeek-V3",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # DeepSeek R1
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1,
        friendly_name="DeepSeek R1 (Original)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="deepseek/deepseek-r1",
                deprecated=True,
                parser=ModelParserID.r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/deepseek-r1",
                deprecated=True,
                parser=ModelParserID.r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                # I want your RAM
                name=ModelProviderName.ollama,
                model_id="deepseek-r1:671b",
                parser=ModelParserID.r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
        ],
    ),
    # DeepSeek R1 Distill Qwen 32B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_distill_qwen_32b,
        friendly_name="DeepSeek R1 Distill Qwen 32B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek/deepseek-r1-distill-qwen-32b",
                deprecated=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                require_openrouter_reasoning=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek-r1:32b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="deepseek-ai/DeepSeek-R1-Distill-Qwen-32B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_function_calling=False,
                reasoning_optional_for_structured_output=True,
            ),
        ],
    ),
    # DeepSeek R1 Distill Llama 70B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_distill_llama_70b,
        friendly_name="DeepSeek R1 Distill Llama 70B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek/deepseek-r1-distill-llama-70b",
                deprecated=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek-r1:70b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-R1-Distill-Llama-70B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="ai/deepseek-r1-distill-llama:70B-Q4_K_M",
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek R1 Distill Qwen 14B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_distill_qwen_14b,
        friendly_name="DeepSeek R1 Distill Qwen 14B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek/deepseek-r1-distill-qwen-14b",
                deprecated=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                openrouter_skip_required_parameters=True,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek-r1:14b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-R1-Distill-Qwen-14B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="deepseek-ai/DeepSeek-R1-Distill-Qwen-14B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek R1 Distill Llama 8B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_distill_llama_8b,
        friendly_name="DeepSeek R1 Distill Llama 8B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_structured_output=False,
                supports_data_gen=False,
                reasoning_capable=True,
                # Best mode, but fails to often to enable without warning
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek/deepseek-r1-distill-llama-8b",
                deprecated=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                openrouter_skip_required_parameters=True,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_structured_output=False,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                # Best mode, but fails to often to enable without warning
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek-r1:8b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                supports_structured_output=False,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                # Best mode, but fails to often to enable without warning
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="ai/deepseek-r1-distill-llama:8B-Q4_K_M",
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek R1 Distill Qwen 7B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_distill_qwen_7b,
        friendly_name="DeepSeek R1 Distill Qwen 7B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                # Best mode, but fails to often to enable without warning
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="deepseek/deepseek-r1-distill-qwen-7b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                # Best mode, but fails to often to enable without warning
                supports_structured_output=False,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek-r1:7b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                # Best mode, but fails to often to enable without warning
                supports_structured_output=False,
                supports_data_gen=False,
                model_id="Pro/deepseek-ai/DeepSeek-R1-Distill-Qwen-7B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # DeepSeek R1 Distill Qwen 1.5B
    KilnModel(
        family=ModelFamily.deepseek,
        name=ModelName.deepseek_r1_distill_qwen_1p5b,
        friendly_name="DeepSeek R1 Distill Qwen 1.5B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_structured_output=False,
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek/deepseek-r1-distill-qwen-1.5b",
                deprecated=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                openrouter_skip_required_parameters=True,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                supports_structured_output=False,
                supports_data_gen=False,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                model_id="deepseek-r1:1.5b",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="deepseek-ai/DeepSeek-R1-Distill-Qwen-1.5B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Dolphin 2.9 Mixtral 8x22B
    KilnModel(
        family=ModelFamily.dolphin,
        name=ModelName.dolphin_2_9_8x22b,
        friendly_name="Dolphin 2.9 8x22B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                model_id="dolphin-mixtral:8x22b",
                uncensored=True,
                suggested_for_uncensored_data_gen=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                model_id="cognitivecomputations/dolphin-mixtral-8x22b",
                deprecated=True,
                uncensored=True,
                suggested_for_uncensored_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Grok 4.7
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_4_7,
        friendly_name="Grok 4.7",
        agent_notes=(
            "Description: xAI's flagship model, the strongest in the Grok 4 line.\n"
            "Lineup: Grok 4 progressed through 4.20, 4.3, 4.5, and 4.7. Grok 4.7 replaced Grok 4.5.\n"
            "Strengths: Competitive coding and agentic benchmarks."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-4.7",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GROK_4_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="low",
                openrouter_reasoning_object=True,
                uncensored=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Grok 4.5
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_4_5,
        friendly_name="Grok 4.5",
        agent_notes=(
            "Description: A mid-generation model in the Grok 4 line.\n"
            "Lineup: Grok 4 progressed through 4.20, 4.3, 4.5, and 4.7. Between 4.3 and 4.7.\n"
            "Superseded by: Grok 4.7, which is stronger across benchmarks."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-4.5",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GROK_4_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="low",
                openrouter_reasoning_object=True,
                uncensored=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Grok 4.3
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_4_3,
        friendly_name="Grok 4.3",
        agent_notes=(
            "Description: An early model in the Grok 4 line.\n"
            "Lineup: Grok 4 progressed through 4.20, 4.3, 4.5, and 4.7. Between 4.20 and 4.5.\n"
            "Superseded by: Grok 4.5, then Grok 4.7."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-4.3",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GROK_4_3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="low",
                openrouter_reasoning_object=True,
                uncensored=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Grok 4.20
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_4_20,
        friendly_name="Grok 4.20",
        agent_notes=(
            "Description: The first model in the Grok 4 line.\n"
            "Lineup: Grok 4 progressed through 4.20, 4.3, 4.5, and 4.7. The 4.20 was the starting point.\n"
            "Superseded by: Grok 4.3, then Grok 4.7."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-4.20",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                uncensored=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Grok 4.1 Fast
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_4_1_fast,
        friendly_name="Grok 4.1 Fast",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-4.1-fast",
                deprecated=True,
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                uncensored=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Grok 4
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_4,
        friendly_name="Grok 4",
        editorial_notes="xAI's flagship model. Less censorship and unfiltered by design.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-4",
                deprecated=True,
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                uncensored=True,
                suggested_for_uncensored_data_gen=False,
            ),
        ],
    ),
    # Grok 3
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_3,
        friendly_name="Grok 3",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-3",
                deprecated=True,
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                uncensored=True,
            ),
        ],
    ),
    # Grok 3 Mini
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_3_mini,
        friendly_name="Grok 3 Mini",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-3-mini",
                deprecated=True,
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                uncensored=True,
            ),
        ],
    ),
    # Grok 2
    KilnModel(
        family=ModelFamily.grok,
        name=ModelName.grok_2,
        friendly_name="Grok 2",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="x-ai/grok-2-1212",
                deprecated=True,
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Qwen 4 Max
    # reasoning_capable left False: reasoning is on by default but can be turned off with the "none" effort.
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_4_max,
        friendly_name="Qwen 4 Max",
        agent_notes=(
            "Description: The flagship model of Alibaba's Qwen4 series.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. Qwen 4 Max replaced Qwen 3.8 Max 0902 at the Max level."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen4-max",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                available_thinking_levels=QWEN_4_MAX_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen4-max",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Qwen 4 35B A3B
    # reasoning_capable left False: reasoning is on by default but can be turned off with the "none" effort.
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_4_35b_a3b,
        friendly_name="Qwen 4 35B A3B",
        agent_notes=(
            "Description: Qwen's small open-weight multimodal MoE in the Qwen4 generation, built on the same architecture as Qwen 4 Max.\n"
            "Lineup: Qwen's open models by size: 27B dense < 35B MoE < larger MoE. Replaced Qwen 3.6 35B A3B. The closed Qwen 4 Max is a separate line.\n"
            "Deployment: MoE with 35B total and 3B active parameters; runs on lightweight hardware."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen4-35b-a3b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                available_thinking_levels=QWEN_4_MAX_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Qwen/Qwen4-35B-A3B",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Qwen 3.8 Max 0902
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_max_0902,
        friendly_name="Qwen 3.8 Max 0902",
        featured_rank=6,
        agent_notes=(
            "Description: Qwen's flagship closed-weight model in the 3.8 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. The 0902 snapshot is the dated release of 3.8 Max.\n"
            "Superseded by: Qwen 4 Max, the Max model of the Qwen4 series.\n"
            "Strengths: Strong at coding, reasoning, and agentic frameworks."
        ),
        tags=[],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="qwen/qwen3.8-max-0902",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Qwen 3.8 Max
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_max,
        friendly_name="Qwen 3.8 Max",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.8-max",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
            # Fireworks does not host a distinct Qwen 3.8 Max: the slug
            # accounts/fireworks/models/qwen3p8-max is an alias whose catalog
            # page is titled "Qwen3.8-2.4T-A95B" (canonical id
            # accounts/fireworks/models/qwen3p8-2p4t-a95b), i.e. it resolves to
            # the Qwen 3.8 2.4T A95B model, not Max. Omitted to avoid misrouting.
            # Together AI does not host Qwen3.8-Max: the API returns HTTP 404
            # "model_not_available" (unlike Qwen 3.7 Max, which Together hosts
            # streaming-only). Omitted until Together adds it.
        ],
    ),
    # Qwen 3.8 Max Prime
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_max_prime,
        friendly_name="Qwen 3.8 Max Prime",
        agent_notes=(
            "Description: Premium tier of Qwen's 3.8 closed lineup, above Max.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. Max Prime uses more compute than Max."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.8-max-prime",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Qwen 3.8 2.4T A95B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_2p4t_a95b,
        friendly_name="Qwen 3.8 2.4T A95B",
        agent_notes=(
            "Description: Qwen's largest open-weight MoE, the open twin of Qwen 3.8 Max.\n"
            "Lineup: Qwen's open models run from 9B through 2.4T. This is the flagship open MoE.\n"
            "Strengths: Strong at coding and reasoning; competitive with closed models at the same tier.\n"
            "Deployment: MoE with 95B active parameters out of 2.4T total."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="qwen/qwen3.8-2.4t-a95b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="accounts/fireworks/models/qwen3p8-2p4t-a95b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3.8-2.4T-A95B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Qwen/Qwen3.8-2.4T-A95B",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Qwen 3.8 Flash
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_flash,
        friendly_name="Qwen 3.8 Flash",
        agent_notes=(
            "Description: Qwen's Flash-tier closed model in the 3.8 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. Flash is the budget tier. Replaced Qwen 3.7 Flash."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="qwen/qwen3.8-flash",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            # Together AI hosts Qwen/Qwen3.8-Flash but only in streaming-only mode
            # (returns HTTP 400 "This model only supports streaming", code
            # streaming_required), which Kiln's non-streaming adapter can't use.
            # Omitted until Together supports non-streaming.
        ],
    ),
    # Qwen 3.8 Omni Flash
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_omni_flash,
        friendly_name="Qwen 3.8 Omni Flash",
        agent_notes=(
            "Description: Qwen's omni-modal Flash model with text, vision, and audio input.\n"
            "Lineup: A multimodal variant of the Flash tier in the Qwen 3.8 generation."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.8-omni-flash",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                    KilnMimeType.OGG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.8 27B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p8_27b,
        friendly_name="Qwen 3.8 27B",
        agent_notes=(
            "Description: Qwen's dense 27B open-weight model in the 3.8 generation.\n"
            "Lineup: Qwen's open models by size: 9B < 27B < 35B MoE < larger MoE. Replaced Qwen 3.6 27B.\n"
            "Useful for: Self-hosted or on-prem work with moderate GPU resources.\n"
            "Deployment: Dense 27B, runs on a single mid-range GPU."
        ),
        tags=["current", "top_open", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.8-27b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="qwen/qwen3.8-27b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                available_thinking_levels=QWEN_3P8_GROQ_THINKING_LEVELS,
                default_thinking_level="medium",
                # Groq serves this model with image input, but no Groq provider in
                # Kiln is wired for multimodal yet, so it stays text-only here.
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="qwen-3.8-27b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=True,
                available_thinking_levels=QWEN_3P8_THINKING_LEVELS,
                default_thinking_level="medium",
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Qwen/Qwen3.8-27B",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3.8-27B",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/qwen/qwen3.8-27b",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=QWEN_3P8_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="xhigh",
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Qwen 3.7 Max
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p7_max,
        friendly_name="Qwen 3.7 Max",
        agent_notes=(
            "Description: Qwen's Max-tier closed model in the 3.7 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. Below Qwen 3.8 Max.\n"
            "Superseded by: Qwen 3.8 Max 0902, the updated Max model."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.7-max",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
            # Fireworks lists qwen3p7-max on its site but the API returns 404 (not deployed).
            # Together AI hosts Qwen/Qwen3.7-Max but only in streaming-only mode
            # (returns HTTP 400 "This model only supports streaming"), which Kiln's
            # non-streaming adapter can't use. Omitted until Together supports non-streaming.
        ],
    ),
    # Qwen 3.7 Plus
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p7_plus,
        friendly_name="Qwen 3.7 Plus",
        agent_notes=(
            "Description: Qwen's Plus-tier closed model in the 3.7 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. Plus sits between Flash and Max.\n"
            "Useful for: Mid-tier tasks where Flash quality is not enough but Max is more than needed."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.7-plus",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3p7-plus",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
        ],
    ),
    # Qwen 3.7 Flash
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p7_flash,
        friendly_name="Qwen 3.7 Flash",
        agent_notes=(
            "Description: Qwen's Flash-tier closed model in the 3.7 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime. Below Qwen 3.8 Flash.\n"
            "Superseded by: Qwen 3.8 Flash, the updated Flash model."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.7-flash",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.6 Plus
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p6_plus,
        friendly_name="Qwen 3.6 Plus",
        agent_notes=(
            "Description: Qwen's Plus-tier closed model in the 3.6 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime.\n"
            "Superseded by: Qwen 3.7 Plus, the updated Plus model."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.6-plus",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3p6-plus",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
        ],
    ),
    # Qwen 3.6 Flash
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p6_flash,
        friendly_name="Qwen 3.6 Flash",
        agent_notes=(
            "Description: Qwen's Flash-tier closed model in the 3.6 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime.\n"
            "Superseded by: Qwen 3.7 Flash, then Qwen 3.8 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.6-flash",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.6 35B A3B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p6_35b_a3b,
        friendly_name="Qwen 3.6 35B A3B",
        agent_notes=(
            "Description: Qwen's efficient open-weight MoE with 3B active parameters.\n"
            "Lineup: Qwen's open models by size: 9B < 27B < 35B MoE < larger. Replaced Qwen 3.5 35B A3B.\n"
            "Superseded by: Qwen 4 35B A3B, the Qwen4-generation model of the same size and architecture class.\n"
            "Deployment: MoE with only 3B active parameters; runs on lightweight hardware."
        ),
        tags=["top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.6-35b-a3b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.6 27B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p6_27b,
        friendly_name="Qwen 3.6 27B",
        agent_notes=(
            "Description: Qwen's dense 27B open-weight model in the 3.6 generation.\n"
            "Lineup: Qwen's open 27B line: 3.5 < 3.6 < 3.8. Below Qwen 3.8 27B.\n"
            "Superseded by: Qwen 3.8 27B, which is stronger at the 27B level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.6-27b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="qwen/qwen3.6-27b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=False,
                supports_function_calling=True,
                available_thinking_levels=QWEN_3P6_GROQ_THINKING_LEVELS,
                default_thinking_level="default",
                # Groq serves this model with image input, but no Groq provider in
                # Kiln is wired for multimodal yet, so it stays text-only here.
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3.6:27b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Qwen/Qwen3.6-27B",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Qwen 3.5 Plus
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_plus,
        friendly_name="Qwen 3.5 Plus",
        agent_notes=(
            "Description: Qwen's Plus-tier closed model in the 3.5 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime.\n"
            "Superseded by: Qwen 3.6 Plus, then Qwen 3.7 Plus."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-plus-02-15",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.5 Flash
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_flash,
        friendly_name="Qwen 3.5 Flash",
        agent_notes=(
            "Description: Qwen's Flash-tier closed model in the 3.5 generation.\n"
            "Lineup: Qwen's closed ladder is Flash < Plus < Max < Max Prime.\n"
            "Superseded by: Qwen 3.6 Flash, then Qwen 3.8 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-flash-02-23",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                # returns empty assistant messages instead of tool calls
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.5 397B (17B Active)
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_397b_a17b,
        friendly_name="Qwen 3.5 397B (17B Active)",
        agent_notes=(
            "Description: Qwen's large open-weight MoE with 17B active parameters.\n"
            "Lineup: Qwen's open models by size. Below the 2.4T A95B, above the 122B A10B.\n"
            "Deployment: MoE with 397B total and 17B active parameters."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-397b-a17b",
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,  # thinking is not always present
                supports_data_gen=True,
                supports_function_calling=False,  # seemed to be some interference between tool calls, json, and thinking
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3.5-397B-A17B",
                deprecated=True,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            # Featherless provider omitted: this model's Featherless deployment
            # returns degenerate output -- it rambles to the 4096 token cap with
            # unrelated word lists, failing even the plaintext test. Not a config
            # issue; the served weights appear broken.
        ],
    ),
    # Qwen 3.5 122B (10B Active)
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_122b_a10b,
        friendly_name="Qwen 3.5 122B (10B Active)",
        agent_notes=(
            "Description: Qwen's mid-size open-weight MoE with 10B active parameters.\n"
            "Lineup: Qwen's open models by size. Below the 397B A17B, above the 35B A3B.\n"
            "Deployment: MoE with 122B total and 10B active parameters."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-122b-a10b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=False,  # Flakey
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.5 35B (3B Active)
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_35b_a3b,
        friendly_name="Qwen 3.5 35B (3B Active)",
        agent_notes=(
            "Description: Qwen's small open-weight MoE in the 3.5 generation.\n"
            "Lineup: Qwen's open models by size. Below the 122B A10B.\n"
            "Superseded by: Qwen 3.6 35B A3B, which is stronger at the same size."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-35b-a3b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                # 3B active params: echoes the JSON schema instead of generating data
                supports_structured_output=False,
                supports_data_gen=False,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.5 27B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_27b,
        friendly_name="Qwen 3.5 27B",
        agent_notes=(
            "Description: Qwen's dense 27B open-weight model in the 3.5 generation.\n"
            "Lineup: Qwen's open 27B line. Below Qwen 3.6 27B.\n"
            "Superseded by: Qwen 3.6 27B, then Qwen 3.8 27B."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-27b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.5 9B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_9b,
        friendly_name="Qwen 3.5 9B",
        agent_notes=(
            "Description: Qwen's small 9B dense open-weight model.\n"
            "Lineup: The smallest Qwen open-weight model in the selected set.\n"
            "Useful for: Budget self-hosted work or on-device tasks.\n"
            "Deployment: Dense 9B, runs on consumer hardware easily."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3.5-9b",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3.5 4B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3p5_4b,
        friendly_name="Qwen 3.5 4B",
        agent_notes=(
            "Description: Qwen's small 4B dense open-weight model in the 3.5 generation.\n"
            "Lineup: Qwen 3.5 open sizes run 0.8B < 2B < 4B < 9B < 27B, then larger MoE models. A step down from Qwen 3.5 9B."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Qwen/Qwen3.5-4B",
                structured_output_mode=StructuredOutputMode.json_instructions,
                # Featherless returns the thinking text inline, ending in </think>.
                reasoning_capable=True,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3.5-4B",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Qwen 3 Next 80B A3B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_next_80b_a3b,
        friendly_name="Qwen 3 Next 80B A3B (Instruct)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-next-80b-a3b-instruct",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3-Next-80B-A3B-Instruct",
                deprecated=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-Next-80B-A3B-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 Next 80B A3B (Thinking)
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_next_80b_a3b_thinking,
        friendly_name="Qwen 3 Next 80B A3B (Thinking)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-next-80b-a3b-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_function_calling=True,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-Next-80B-A3B-Thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_function_calling=True,
                reasoning_capable=True,
                siliconflow_enable_thinking=True,
            ),
        ],
    ),
    # Qwen 3 Max Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_max_thinking,
        friendly_name="Qwen 3 Max Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-max-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_function_calling=True,
                # Adaptive reasoning: does not always emit reasoning, so keep
                # reasoning_capable=False to avoid "no reasoning returned" errors.
            ),
        ],
    ),
    # Qwen 3 Max
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_max,
        friendly_name="Qwen 3 Max",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-max",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_function_calling=True,
            ),
        ],
    ),
    # Qwen 3 235B (22B Active) 2507 Version
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_235b_a22b_2507,
        friendly_name="Qwen 3 235B (22B Active) 2507",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-235b-a22b-thinking-2507",
                deprecated=True,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:235b-a22b-thinking-2507-q4_K_M",
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-235b-a22b-thinking-2507",
                deprecated=True,
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3-235B-A22B-Thinking-2507",
                deprecated=True,
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Qwen/Qwen3-235B-A22B-Thinking-2507",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Qwen 3 235B (22B Active)
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_235b_a22b,
        friendly_name="Qwen 3 235B (22B Active)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-235b-a22b",
                deprecated=True,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:235b-a22b",
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-235b-a22b",
                deprecated=True,
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3-235B-A22B-fp8-tput",
                deprecated=True,
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-235B-A22B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                siliconflow_enable_thinking=True,
                supports_data_gen=True,
            ),
        ],
    ),
    # Qwen 3 235B (22B Active) 2507 Version Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_235b_a22b_2507_no_thinking,
        friendly_name="Qwen 3 235B (22B Active) 2507 Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-235b-a22b-2507",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:235b-a22b-instruct-2507-q4_K_M",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-235b-a22b-instruct-2507",
                deprecated=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3-235B-A22B-Instruct-2507-tput",
                deprecated=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Qwen 3 235B (22B Active) Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_235b_a22b_no_thinking,
        friendly_name="Qwen 3 235B (22B Active) Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-235b-a22b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
                reasoning_capable=False,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:235b-a22b",
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-235b-a22b",
                deprecated=True,
                supports_data_gen=True,
                formatter=ModelFormatterID.qwen3_style_no_think,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen3-235B-A22B-fp8-tput",
                deprecated=True,
                supports_data_gen=True,
                formatter=ModelFormatterID.qwen3_style_no_think,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-235B-A22B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                siliconflow_enable_thinking=False,
                supports_data_gen=True,
            ),
        ],
    ),
    # Qwen 3 32B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_32b,
        friendly_name="Qwen 3 32B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="Qwen/Qwen3-32B",
                deprecated=True,
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                # This model doesn't return reasoning content after a tool call so we need to allow optional reasoning.
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-32b",
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=True,
                # Not reliable, even for simple functions
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:32b",
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-32B",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="qwen-3-32b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                reasoning_capable=True,
                # This model doesn't return reasoning content after a tool call so we need to allow optional reasoning.
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Qwen 3 32B No Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_32b_no_thinking,
        friendly_name="Qwen 3 32B Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-32b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:32b",
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="qwen-3-32b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Qwen 3 30B (3B Active) 2507 Version
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_30b_a3b_2507,
        friendly_name="Qwen 3 30B (3B Active) 2507",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:30b-a3b-thinking-2507-q4_K_M",
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/qwen3:30B-A3B-Q4_K_M",
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # Qwen 3 30B (3B Active)
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_30b_a3b,
        friendly_name="Qwen 3 30B (3B Active)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-30b-a3b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:30b-a3b",
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-30b-a3b",
                deprecated=True,
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-30B-A3B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=True,
            ),
        ],
    ),
    # Qwen 3 30B (3B Active) 2507 Version Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_30b_a3b_2507_no_thinking,
        friendly_name="Qwen 3 30B (3B Active) 2507 Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-30b-a3b-instruct-2507",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:30b-a3b-instruct-2507-q8_0",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # Qwen 3 30B (3B Active) Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_30b_a3b_no_thinking,
        friendly_name="Qwen 3 30B (3B Active) Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-30b-a3b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:30b-a3b",
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-30b-a3b",
                deprecated=True,
                supports_data_gen=True,
                formatter=ModelFormatterID.qwen3_style_no_think,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Qwen 3 14B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_14b,
        friendly_name="Qwen 3 14B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-14b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:14b",
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-14B",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                reasoning_capable=True,
                siliconflow_enable_thinking=True,
                reasoning_optional_for_structured_output=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/qwen3:14B-Q6_K",
                supports_data_gen=True,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 14B Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_14b_no_thinking,
        friendly_name="Qwen 3 14B Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-14b",
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:14b",
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-14B",
                formatter=ModelFormatterID.qwen3_style_no_think,
                structured_output_mode=StructuredOutputMode.json_schema,
                siliconflow_enable_thinking=False,
                supports_data_gen=True,
            ),
        ],
    ),
    # Qwen 3 8B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_8b,
        friendly_name="Qwen 3 8B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-8b",
                deprecated=True,
                supports_structured_output=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:8b",
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-8B",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                siliconflow_enable_thinking=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/qwen3:8B-Q4_K_M",
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 8B Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_8b_no_thinking,
        friendly_name="Qwen 3 8B Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-8b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                parser=ModelParserID.optional_r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:8b",
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-8B",
                structured_output_mode=StructuredOutputMode.json_schema,
                siliconflow_enable_thinking=False,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 4B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_4b,
        friendly_name="Qwen 3 4B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-4b:free",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:4b",
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 4B Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_4b_no_thinking,
        friendly_name="Qwen 3 4B Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-4b:free",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                parser=ModelParserID.optional_r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:4b",
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 0.6B Non-Thinking -- not respecting /no_think tag, skipping
    # Qwen 3 1.7B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_1p7b,
        friendly_name="Qwen 3 1.7B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-1.7b:free",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:1.7b",
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 1.7B Non-Thinking
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_1p7b_no_thinking,
        friendly_name="Qwen 3 1.7B Non-Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-1.7b:free",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                parser=ModelParserID.optional_r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:1.7b",
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 0.6B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_0p6b,
        friendly_name="Qwen 3 0.6B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-0.6b-04-28:free",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3:0.6b",
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/qwen3:0.6B-F16",
                supports_data_gen=False,
                reasoning_capable=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 3 235B (22B Active) VL Instruct
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_235b_a22b_no_thinking,
        friendly_name="Qwen 3 VL Instruct 235B / 22B Active (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen3-vl-235b-a22b-instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-vl-235b-a22b-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                formatter=ModelFormatterID.qwen3_style_no_think,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-235B-A22B-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                supports_function_calling=False,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL 32B Instruct
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_32b_no_thinking,
        friendly_name="Qwen 3 VL Instruct 32B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-32B-Instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_function_calling=False,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL 30B (3B Active) Instruct
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_30b_a3b_no_thinking,
        friendly_name="Qwen 3 VL Instruct 30B / 3B Active (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-vl-30b-a3b-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-30B-A3B-Instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL 8B Instruct
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_8b_no_thinking,
        friendly_name="Qwen 3 VL Instruct 8B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-8B-Instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL Thinking 235B / 22B Active
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_235b_a22b,
        friendly_name="Qwen 3 VL Thinking 235B / 22B Active (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3-vl:235b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-vl-235b-a22b-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-235B-A22B-Thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL Thinking 32B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_32b,
        friendly_name="Qwen 3 VL Thinking 32B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3-vl:32b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-32B-Thinking",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL Thinking 30B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_30b,
        friendly_name="Qwen 3 VL Thinking 30B / 3B Active (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3-vl:30b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen3-vl-30b-a3b-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-30B-A3B-Thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL Thinking 8B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_8b,
        friendly_name="Qwen 3 VL Thinking 8B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3-vl:8b",
                ollama_model_aliases=[
                    "qwen3-vl",
                ],
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen3-VL-8B-Thinking",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 3 VL Thinking 4B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_4b,
        friendly_name="Qwen 3 VL Thinking 4B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3-vl:4b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
        ],
    ),
    # Qwen 3 VL Thinking 2B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_3_vl_2b,
        friendly_name="Qwen 3 VL Thinking 2B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen3-vl:2b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=False,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
        ],
    ),
    # Qwen Long L1 32B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_long_l1_32b,
        friendly_name="QwenLong L1 32B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Tongyi-Zhiwen/QwenLong-L1-32B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # QwQ 32B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwq_32b,
        friendly_name="QwQ 32B (Qwen Reasoning)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwq-32b",
                deprecated=True,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                r1_openrouter_options=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwq",
                reasoning_capable=True,
                parser=ModelParserID.r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/QwQ-32B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.r1_thinking,
                reasoning_capable=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/QwQ-32B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/qwq:32B-Q4_K_M",
                reasoning_capable=True,
                parser=ModelParserID.r1_thinking,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 2.5 VL 72B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_vl_72b,
        friendly_name="Qwen 2.5 VL 72B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5vl:72b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen2.5-vl-72b-instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen2.5-VL-72B-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="Qwen/Qwen2.5-VL-72B-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # supports video, but LiteLLM fails request validation
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 2.5 VL 32B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_vl_32b,
        friendly_name="Qwen 2.5 VL 32B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5vl:32b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen2.5-vl-32b-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Qwen/Qwen2.5-VL-32B-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/qwen2p5-vl-32b-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 2.5 VL 7B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_vl_7b,
        friendly_name="Qwen 2.5 VL 7B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5vl:7b",
                supports_structured_output=False,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen-2.5-vl-7b-instruct",
                deprecated=True,
                supports_structured_output=False,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/Qwen/Qwen2.5-VL-7B-Instruct",
                deprecated=True,
                supports_structured_output=False,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Qwen 2.5 VL 3B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_vl_3b,
        friendly_name="Qwen 2.5 VL 3B (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5vl:3b",
                supports_structured_output=False,
                supports_function_calling=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
        ],
    ),
    # Qwen 2.5 72B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_72b,
        friendly_name="Qwen 2.5 72B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen-2.5-72b-instruct",
                # Not consistent with structure data. Works sometimes but not often
                supports_structured_output=False,
                supports_data_gen=False,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5:72b",
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                provider_finetune_id="Qwen/Qwen2.5-72B-Instruct",
            ),
        ],
    ),
    # Qwen 2.5 14B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_14b,
        friendly_name="Qwen 2.5 14B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                provider_finetune_id="Qwen/Qwen2.5-14B-Instruct",
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5:14b",
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Qwen 2.5 7B
    KilnModel(
        family=ModelFamily.qwen,
        name=ModelName.qwen_2p5_7b,
        friendly_name="Qwen 2.5 7B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="qwen/qwen-2.5-7b-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.ollama,
                model_id="qwen2.5",
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.docker_model_runner,
                model_id="ai/qwen2.5:7B-Q4_K_M",
                supports_function_calling=False,
            ),
        ],
    ),
    # GLM 5.4
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_4,
        friendly_name="GLM 5.4",
        agent_notes=(
            "Description: Z.ai's flagship in the GLM 5.4 generation, and its first flagship with native image and video input.\n"
            "Lineup: GLM generations progress 4.x < 5 < 5.1 < 5.2 < 5.3 < 5.4. Replaced GLM 5.3 at the base level."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5.4",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
                supports_data_gen=True,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
        ],
    ),
    # GLM 5.3
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_3,
        friendly_name="GLM 5.3",
        featured_rank=7,
        editorial_notes="Z.ai's flagship in the GLM 5.3 generation, with a 1M token context window and configurable reasoning. Strong long-horizon agentic and coding performance.",
        agent_notes=(
            "Description: Zhipu AI's open-weight flagship in the GLM 5.3 generation.\n"
            "Lineup: GLM generations progress 4.x < 5 < 5.1 < 5.2 < 5.3. Within 5.3: Flash < FlashX < base < Prime. Replaced GLM 5.2.\n"
            "Superseded by: GLM 5.4, the base-level model of the next GLM generation, which adds image and video input.\n"
            "Same weights: GLM 5.3 Fast is a faster hosted version.\n"
            "Strengths: Strong at coding and agentic tasks with hybrid reasoning."
        ),
        tags=["top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="z-ai/glm-5.3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="zai-org/GLM-5.3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="accounts/fireworks/models/glm-5p3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/GLM-5.3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="zai-org/GLM-5.3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/zai-org/glm-5.3",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GLM_5_3_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="max",
            ),
        ],
    ),
    # GLM 5.3 Fast — Fireworks speed-optimized serving of GLM 5.3 (routers/ slug, ~2x throughput)
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_3_fast,
        friendly_name="GLM 5.3 Fast",
        agent_notes=(
            "Description: Speed-optimized serving of GLM 5.3.\n"
            "Lineup: Within GLM 5.3: Flash < FlashX < base < Prime. Fast is a throughput variant of the base.\n"
            "Superseded by: GLM 5.4, which replaced the standard GLM 5.3.\n"
            "Same weights: GLM 5.3 is the standard version; GLM 5.3 Fast is a faster hosted version.\n"
            "Useful for: Not the fastest model overall, but the faster way to run GLM 5.3."
        ),
        tags=["top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="accounts/fireworks/routers/glm-5p3-fast",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
        ],
    ),
    # GLM 5.3 Prime
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_3_prime,
        friendly_name="GLM 5.3 Prime",
        agent_notes=(
            "Description: Premium tier of GLM 5.3 with higher quality.\n"
            "Lineup: Within GLM 5.3: Flash < FlashX < base < Prime. Prime is the top tier."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5.3-prime",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
            ),
        ],
    ),
    # GLM 5.3 Flash
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_3_flash,
        friendly_name="GLM 5.3 Flash",
        agent_notes=(
            "Description: Budget model in the GLM 5.3 generation.\n"
            "Lineup: Within GLM 5.3: Flash < FlashX < base < Prime. Flash is the entry tier.\n"
            "Useful for: High-volume lightweight tasks."
        ),
        tags=["current", "top_value"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="z-ai/glm-5.3-flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="zai-org/GLM-5.3-Flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                suggested_for_synthetic_user=True,
                model_id="accounts/fireworks/models/glm-5p3-flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
                available_thinking_levels=GLM_5P3_FLASH_FIREWORKS_THINKING_LEVELS,
                default_thinking_level="max",
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                suggested_for_synthetic_user=True,
                model_id="zai-org/GLM-5.3-Flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/zai-org/glm-5.3-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GLM_5_3_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="max",
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # GLM 5.3 FlashX
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_3_flashx,
        friendly_name="GLM 5.3 FlashX",
        agent_notes=(
            "Description: Mid-tier model in the GLM 5.3 generation.\n"
            "Lineup: Within GLM 5.3: Flash < FlashX < base < Prime. FlashX sits between Flash and base."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5.3-flashx",
                structured_output_mode=StructuredOutputMode.json_instructions,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_3_flashx_legal,
        friendly_name="GLM 5.3 FlashX Legal",
        agent_notes=(
            "Description: Legal-domain variant of GLM 5.3 FlashX.\n"
            "Lineup: A domain-specific variant of FlashX, tuned for legal tasks."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5.3-flashx-legal",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # GLM 5.2
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_2,
        friendly_name="GLM 5.2",
        agent_notes=(
            "Description: Zhipu AI's open-weight flagship in the GLM 5.2 generation.\n"
            "Lineup: GLM generations: 4.x < 5 < 5.1 < 5.2 < 5.3. Below GLM 5.3.\n"
            "Superseded by: GLM 5.3, which is stronger across benchmarks."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5.2",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/glm-5p2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="zai-org/GLM-5.2",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/GLM-5.2",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="zai-org/GLM-5.2",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/zai-org/glm-5.2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=GLM_5_2_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="max",
            ),
        ],
    ),
    # GLM 5.2 Fast — Fireworks speed-optimized serving of GLM 5.2 (routers/ slug, ~2x throughput)
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_2_fast,
        friendly_name="GLM 5.2 Fast",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/routers/glm-5p2-fast",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # GLM 5.1
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_1,
        friendly_name="GLM 5.1",
        agent_notes=(
            "Description: Zhipu AI's model in the GLM 5.1 generation.\n"
            "Lineup: GLM generations: 4.x < 5 < 5.1 < 5.2 < 5.3.\n"
            "Superseded by: GLM 5.2, then GLM 5.3."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5.1",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/glm-5p1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="zai-org/GLM-5.1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/zai-org/GLM-5.1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="zai-org/GLM-5.1",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # GLM 5V Turbo
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5v_turbo,
        friendly_name="GLM 5V Turbo (Vision-Language)",
        agent_notes=(
            "Description: GLM 5 with vision support.\n"
            "Lineup: A multimodal variant in the GLM 5 generation.\n"
            "Superseded by: GLM 5.3 FlashX, which includes multimodal capabilities."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5v-turbo",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # GLM 5 Turbo
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5_turbo,
        friendly_name="GLM 5 Turbo",
        agent_notes=(
            "Description: Speed-optimized variant in the GLM 5 generation.\n"
            "Lineup: Below GLM 5.1 in the GLM progression.\n"
            "Superseded by: GLM 5.1, then GLM 5.3."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5-turbo",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
        ],
    ),
    # GLM 5
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_5,
        friendly_name="GLM 5",
        agent_notes=(
            "Description: Zhipu AI's model in the GLM 5 generation.\n"
            "Lineup: GLM generations: 4.x < 5 < 5.1 < 5.2 < 5.3.\n"
            "Superseded by: GLM 5.1, then GLM 5.3."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-5",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/glm-5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="zai-org/GLM-5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/zai-org/GLM-5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="zai-org/GLM-5",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # GLM 4.7
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_7,
        friendly_name="GLM 4.7",
        agent_notes=(
            "Description: Zhipu AI's model in the GLM 4.7 generation.\n"
            "Lineup: Below GLM 5 in the GLM progression.\n"
            "Superseded by: GLM 5, then GLM 5.3."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.7",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/zai-org/GLM-4.7",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="zai-glm-4.7",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="zai-org/GLM-4.7",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # GLM 4.7 Flash. Not available on siliconflow cn yet.
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_7_flash,
        friendly_name="GLM 4.7 Flash",
        editorial_notes="Cost-effective, fast, and open model from Z.ai.",
        agent_notes=(
            "Description: Budget model in the GLM 4.7 generation.\n"
            "Lineup: Flash tier in the 4.7 generation, below GLM 5.3 Flash.\n"
            "Superseded by: GLM 5.3 Flash, which is stronger at the Flash level."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.7-flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/zai-org/glm-4.7-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # GLM 4.6V
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_6v,
        friendly_name="GLM 4.6V (Vision-Language)",
        agent_notes=(
            "Description: Early GLM vision-language model in the 4.6 generation.\n"
            "Lineup: Below GLM 4.7 in the GLM progression.\n"
            "Superseded by: GLM 5v Turbo, then GLM 5.3."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.6v",
                structured_output_mode=StructuredOutputMode.function_calling,
                reasoning_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/glm-4.6v",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.function_calling,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
        ],
    ),
    # GLM 4.6
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_6,
        friendly_name="GLM 4.6",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.6:exacto",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/GLM-4.6",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.cerebras,
                model_id="zai-glm-4.6",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
            ),
        ],
    ),
    # GLM 4.5V
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_5v,
        friendly_name="GLM 4.5V (Vision-Language)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.5v",
                deprecated=True,
                supports_structured_output=False,
                reasoning_capable=True,
                supports_data_gen=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/GLM-4.5V",
                deprecated=True,
                supports_structured_output=False,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
                max_parallel_requests=1,
            ),
            # fireworks currently has it but not serverless
        ],
    ),
    # GLM 4.5
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_5,
        friendly_name="GLM 4.5",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/glm-4p5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/GLM-4.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
            ),
        ],
    ),
    # GLM 4.5 AIR
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_5_air,
        friendly_name="GLM 4.5 AIR",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="z-ai/glm-4.5-air",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/glm-4p5-air",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="zai-org/GLM-4.5-Air-FP8",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="zai-org/GLM-4.5-Air",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
            ),
        ],
    ),
    # GLM 4.1V 9B
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_4_1v_9b_thinking,
        friendly_name="GLM-4.1V 9B Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/THUDM/GLM-4.1V-9B-Thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # GLM Z1 32B 0414
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_z1_32b_0414,
        friendly_name="GLM-Z1 32B 0414",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="THUDM/GLM-Z1-32B-0414",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # GLM Z1 9B 0414
    KilnModel(
        family=ModelFamily.glm,
        name=ModelName.glm_z1_9b_0414,
        friendly_name="GLM-Z1 9B 0414",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="THUDM/GLM-Z1-9B-0414",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k3_1_pro,
        friendly_name="Kimi K3.1 Pro",
        agent_notes=(
            "Description: Moonshot AI's premium flagship in the K3 line.\n"
            "Lineup: Kimi's line: K2 < K3 < K3.1 Pro. K3.1 Pro is a higher-tier update to K3.\n"
            "Strengths: Strong coding and agentic benchmarks."
        ),
        tags=["current", "recommended"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="moonshotai/kimi-k3.1-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="moonshotai/Kimi-K3.1-Pro",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="moonshotai/Kimi-K3.1-Pro",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Kimi K3
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k3,
        friendly_name="Kimi K3",
        featured_rank=5,
        editorial_notes="Open, state-of-the-art model from Moonshot AI. 2.8T-parameter MoE with a 1M token context, configurable reasoning, and strong agentic performance.",
        agent_notes=(
            "Description: Moonshot AI's open-weight flagship, one of the largest open models.\n"
            "Lineup: Kimi's line: K2 < K3 < K3.1 Pro. K3 is the base flagship.\n"
            "Same weights: Kimi K3 Fast is a faster hosted version.\n"
            "Strengths: Strong at coding and agentic tasks; competitive with closed models.\n"
            "Deployment: Very large model at 2.8T parameters."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="moonshotai/kimi-k3",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=KIMI_K3_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="accounts/fireworks/models/kimi-k3",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="moonshotai/Kimi-K3",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            # SiliconFlow provider omitted: moonshotai/Kimi-K3 returns HTTP 400
            # "Model does not exist" on the .cn endpoint Kiln uses (it appears live
            # on the .com site only).
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                suggested_for_evals=True,
                suggested_for_data_gen=True,
                model_id="moonshotai/Kimi-K3",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Kimi K3 Fast — Fireworks speed-optimized serving of Kimi K3 (routers/ slug)
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k3_fast,
        friendly_name="Kimi K3 Fast",
        agent_notes=(
            "Description: Speed-optimized serving of Kimi K3.\n"
            "Lineup: Kimi's line: K2 < K3 < K3.1 Pro. K3 Fast is a throughput variant of K3.\n"
            "Same weights: Kimi K3 is the standard version; Kimi K3 Fast is a faster hosted version."
        ),
        tags=[],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/routers/kimi-k3-fast",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Kimi K2.6
    # Not available on Together AI serverless yet
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k2_6,
        friendly_name="Kimi K2.6",
        editorial_notes="Open, state-of-the-art model from Moonshot AI. Excellent price-to-performance ratio. Enhanced agent planning and reasoning capabilities.",
        agent_notes=(
            "Description: A mid-generation Kimi model with multimodal support.\n"
            "Lineup: Kimi's line: K2 < K3. K2.6 is in the K2 generation.\n"
            "Superseded by: Kimi K3, which is substantially stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/kimi-k2p6",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="moonshotai/kimi-k2.6",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                supports_doc_extraction=True,
                # OpenRouter reports reasoning support via include_reasoning parameter
                # but similar to K2.5, it doesn't always return reasoning in the response
                # reasoning_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            # Together AI provider commented out - model not available yet
            # Check https://api.together.ai/models for availability
            # KilnModelProvider(
            #     name=ModelProviderName.together_ai,
            #     model_id="moonshotai/Kimi-K2.6",
            #     structured_output_mode=StructuredOutputMode.json_instructions,
            #     supports_data_gen=True,
            #     multimodal_capable=True,
            #     supports_vision=True,
            #     supports_doc_extraction=True,
            #     multimodal_mime_types=[
            #         KilnMimeType.PDF,
            #         KilnMimeType.TXT,
            #         KilnMimeType.MD,
            #         KilnMimeType.JPG,
            #         KilnMimeType.PNG,
            #     ],
            #     multimodal_requires_pdf_as_image=True,
            # ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/moonshotai/Kimi-K2.6",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="moonshotai/Kimi-K2.6",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/moonshotai/kimi-k2.6",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=KIMI_K2_6_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="high",
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Kimi K2.5
    # Not available on SiliconFlow CN yet
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k2_5,
        friendly_name="Kimi K2.5",
        editorial_notes="Open, state-of-the-art model from Moonshot AI. Excellent price-to-performance ratio.",
        agent_notes=(
            "Description: An earlier Kimi model in the K2 generation.\n"
            "Lineup: Kimi's line: K2 < K3. Below K2.6.\n"
            "Superseded by: Kimi K2.6, then Kimi K3."
        ),
        providers=[
            # Fireworks provider commented out due to immutable parameter requirements:
            # top_p must be exactly 0.95 (thinking mode) or temperature must be 0.6 (non-thinking mode)
            # We currently always send temperature=1.0 and top_p=1.0 from run_config, which causes errors.
            # In the future maybe Fireworks will make this easier to work with, or Kiln will add some sort of fixed params for thinking mode settings.
            # KilnModelProvider(
            #     name=ModelProviderName.fireworks_ai,
            #     model_id="accounts/fireworks/models/kimi-k2p5",
            #     structured_output_mode=StructuredOutputMode.json_schema,
            #     supports_data_gen=True,
            #     multimodal_capable=True,
            #     supports_vision=True,
            #     supports_doc_extraction=True,
            #     multimodal_mime_types=[
            #         KilnMimeType.JPG,
            #         KilnMimeType.PNG,
            #     ],
            # ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="moonshotai/kimi-k2.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                supports_doc_extraction=True,
                # while the model is capable of reasoning, it doesn't always return it in the response, so disabling it here
                # reasoning_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="moonshotai/Kimi-K2.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="moonshotai/Kimi-K2.5",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
        ],
    ),
    # Kimi K2 Thinking
    # Not hosted on Groq, and Together AI yet
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k2_thinking,
        friendly_name="Kimi K2 Thinking",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/kimi-k2-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="moonshotai/kimi-k2-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/moonshotai/Kimi-K2-Thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="moonshotai/Kimi-K2-Thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Kimi K2 Instruct 0905
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k2_0905,
        friendly_name="Kimi K2 0905",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="moonshotai/kimi-k2-0905:exacto",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/kimi-k2-instruct-0905",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="moonshotai/Kimi-K2-Instruct-0905",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                # this model on this provider currently fails the tool call test, but might work in the future
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="moonshotai/kimi-k2-instruct-0905",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/moonshotai/Kimi-K2-Instruct-0905",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # Kimi K2 Instruct
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_k2,
        friendly_name="Kimi K2",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/kimi-k2-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="moonshotai/kimi-k2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="moonshotai/Kimi-K2-Instruct",
                deprecated=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
            ),
            KilnModelProvider(
                name=ModelProviderName.groq,
                model_id="moonshotai/kimi-k2-instruct",
                deprecated=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="Pro/moonshotai/Kimi-K2-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.kimi,
        name=ModelName.kimi_dev_72b,
        friendly_name="Kimi Dev 72B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="moonshotai/Kimi-Dev-72B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                reasoning_optional_for_structured_output=True,
                supports_function_calling=False,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.ernie,
        name=ModelName.ernie_light_dt_1_0,
        friendly_name="Ernie Light DT 1.0",
        agent_notes=(
            "Description: Baidu's light model built on open-source GLM models, with the Baidu Sparse Attention mechanism from Baidu Search's Lightning model.\n"
            "Lineup: A light model in Baidu's ERNIE family. The sources checked do not place it against Baidu's larger ERNIE models."
        ),
        editorial_notes="Baidu's ERNIE-Light-DT-1.0, built on open GLM models with Baidu Sparse Attention. Text only, 1M context. Not recommended as an eval judge: in testing it sometimes gave ratings outside the requested scale.",
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="baidu/ernie-light-dt-1.0-intl",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=ERNIE_LIGHT_DT_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="max",
                openrouter_reasoning_object=True,
                supports_data_gen=True,
            ),
        ],
    ),
    # Ernie 4.5 300B A47B
    KilnModel(
        family=ModelFamily.ernie,
        name=ModelName.ernie_4_5_300b_a47b,
        friendly_name="Ernie 4.5 300B A47B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="baidu/ernie-4.5-300b-a47b",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                r1_openrouter_options=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="baidu/ERNIE-4.5-300B-A47B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # No thinking levels on Fireworks: Fireworks publishes no effort list for this model.
    # reasoning_capable left False: reasoning is on by default but can be turned off with the "none" effort.
    KilnModel(
        family=ModelFamily.hunyuan,
        name=ModelName.hunyuan_hy4_1_flash,
        friendly_name="Hunyuan Hy4.1 Flash",
        agent_notes=(
            "Description: Tencent's cost-efficient multimodal reasoning model in the Hunyuan Hy4.1 generation, with more post-training than Hy4 Flash for knowledge work, frontend development and computer use.\n"
            "Lineup: Below Hunyuan Hy4, with about a quarter of Hy4's parameters. Replaced Hunyuan Hy4 Flash.\n"
            "Deployment: MoE with 220B total and 12B active parameters."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="tencent/hy4.1-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=KIMI_K2_6_CLOUDFLARE_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/hy4p1-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # reasoning_capable left False: reasoning is on by default but can be turned off with the "none" effort.
    KilnModel(
        family=ModelFamily.hunyuan,
        name=ModelName.hunyuan_hy4,
        friendly_name="Hunyuan Hy4",
        agent_notes=(
            "Description: Tencent's reasoning model in the Hunyuan Hy4 generation.\n"
            "Lineup: Hunyuan progressed from Hy3 to Hy4. Hy4 replaced Hy3."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="tencent/hy4",
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=DEEPSEEK_V4_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="tencent/Hy4",
                structured_output_mode=StructuredOutputMode.json_instructions,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="tencent/Hy4",
                structured_output_mode=StructuredOutputMode.json_instructions,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
            ),
        ],
    ),
    # Hy4 Flash is Tencent's lower-cost Hy4 variant. OpenRouter lists no reasoning efforts for it, so it has no thinking levels.
    # reasoning_capable left False: reasoning is on by default but not mandatory, so a response can carry no reasoning.
    KilnModel(
        family=ModelFamily.hunyuan,
        name=ModelName.hunyuan_hy4_flash,
        friendly_name="Hunyuan Hy4 Flash",
        agent_notes=(
            "Description: Tencent's cost-efficient variant of Hunyuan Hy4, for code assistance and agent workloads.\n"
            "Lineup: Below Hunyuan Hy4, with about a quarter of Hy4's parameters. It has its own weights, so it is not a serving variant of Hy4.\n"
            "Superseded by: Hunyuan Hy4.1 Flash, the next Flash release, with more post-training."
        ),
        editorial_notes="Tencent's lower-cost Hy4 variant. Text and image input, 1M context. Not recommended as an eval judge: in testing it sometimes gave ratings outside the requested scale.",
        tags=["top_value"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="tencent/hy4-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/hy4-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="tencent/Hy4-flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
            ),
        ],
    ),
    # Hunyuan Hy3 — Tencent's 295B MoE (21B active), 256K context, text-only reasoning + tool-calling model.
    # reasoning_capable left False: Hy3 has adaptive/hybrid thinking (a no_think toggle) and can return no reasoning.
    KilnModel(
        family=ModelFamily.hunyuan,
        name=ModelName.hunyuan_hy3,
        friendly_name="Hunyuan Hy3",
        agent_notes=(
            "Description: Tencent's reasoning model in the Hunyuan Hy3 generation.\n"
            "Lineup: Below Hunyuan Hy4 in the Hunyuan progression.\n"
            "Superseded by: Hunyuan Hy4, which improves reasoning quality."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="tencent/hy3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="tencent/Hy3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_function_calling=False,
            ),
        ],
    ),
    # Hunyuan A13B Instruct
    KilnModel(
        family=ModelFamily.hunyuan,
        name=ModelName.hunyuan_a13b,
        friendly_name="Hunyuan A13B",
        providers=[
            # Openrouter provider for this model exists but currently wrongly parses the answer
            # it returns the reasoning at the right place, but wraps the answer (even JSON response)
            # between <answer> and </answer> tags
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="tencent/Hunyuan-A13B-Instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                siliconflow_enable_thinking=True,
                reasoning_optional_for_structured_output=True,
                supports_data_gen=False,
                supports_function_calling=False,
            ),
        ],
    ),
    # Minimax M4
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m4,
        friendly_name="Minimax M4",
        agent_notes=(
            "Description: MiniMax's flagship multimodal reasoning model in the M4 generation, built for agentic work, software engineering and long-horizon tasks.\n"
            "Lineup: MiniMax progressed through M2.x < M3 < M3.1 < M4. Priced well above MiniMax M3.1 Flash, the lower-price model of the M3.1 generation.\n"
            "Deployment: MoE with 2.74T total and 66B active parameters."
        ),
        tags=["current"],
        providers=[
            # OpenRouter lists response_format but not structured_outputs, and reasoning
            # is mandatory (no Off level). LiteLLM rewrites reasoning_effort="max" to
            # "xhigh" for OpenRouter, so the effort goes in the reasoning object.
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m4",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                available_thinking_levels=GPT_6_ASTRA_OPENAI_THINKING_LEVELS,
                default_thinking_level="max",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents (via PDF-as-image)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            # Fireworks lists image input and tools for M4 but publishes no effort
            # levels, so this entry has no thinking levels.
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m4",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m3_1_flash,
        friendly_name="Minimax M3.1 Flash",
        editorial_notes="MiniMax's faster M3.1 variant. 1M context, native image and video input, built for agentic tasks.",
        agent_notes=(
            "Description: MiniMax's flagship MoE model in the M3.1 generation.\n"
            "Lineup: MiniMax progressed through M2.x < M3 < M3.1. Replaced MiniMax M3.\n"
            "Strengths: Strong coding and agentic benchmarks.\n"
            "Deployment: MoE with 428B total and 23B active parameters."
        ),
        tags=["current", "top_value", "top_open"],
        providers=[
            # Unlike M3, M3.1 Flash does not always return reasoning on OpenRouter,
            # so the R1 parser and required reasoning are off.
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m3.1-flash",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents (via PDF-as-image)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            # Fireworks lists image input for M3.1 Flash, unlike its text-only M3.
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m3p1-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
            # Together serves the raw weights, which can emit <think> inline, so the
            # optional parser strips the tags when present.
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="MiniMaxAI/MiniMax-M3.1-Flash",
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # Minimax M3
    # 1M context, native multimodal (text/image/video input), sparse attention
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m3,
        friendly_name="Minimax M3",
        agent_notes=(
            "Description: MiniMax's MoE model in the M3 generation.\n"
            "Lineup: MiniMax progressed through M2.x < M3 < M3.1.\n"
            "Superseded by: MiniMax M3.1 Flash, which is stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m3",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                reasoning_capable=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                parser=ModelParserID.r1_thinking,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # documents (via PDF-as-image)
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            # Fireworks exposes M3 as a text-only endpoint (no vision/video input).
            # Unlike OpenRouter, Fireworks does not emit reasoning unless a reasoning
            # effort is explicitly requested, so we treat it as a standard model here
            # and let Kiln drive chain-of-thought via the multi-turn COT strategy.
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m3",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            # Together serves the raw weights, which emit <think> inline (like
            # Featherless below). Use the optional parser so the tags are stripped
            # when present, and leave reasoning_capable False since M3 does not always
            # emit reasoning. Together advertises this as a text chat endpoint, so no
            # vision/multimodal here.
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="MiniMaxAI/MiniMax-M3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
            # Featherless serves the raw weights, which emit <think> inline. Use the
            # optional parser so the tags are stripped when present, and leave
            # reasoning_capable False since (per the Fireworks note above) M3 does not
            # always emit reasoning -- requiring it would error on those responses.
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="MiniMaxAI/MiniMax-M3",
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
                supports_data_gen=True,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Minimax M2.7
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m2_7,
        friendly_name="Minimax M2.7",
        agent_notes=(
            "Description: An incremental update in the MiniMax M2 generation.\n"
            "Lineup: Below MiniMax M3 in the MiniMax progression.\n"
            "Superseded by: MiniMax M3, then M3.1 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m2.7",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                reasoning_capable=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                parser=ModelParserID.r1_thinking,
            ),
            # Fireworks exposes M2.7 as a text-only endpoint and does not emit
            # reasoning unless a reasoning effort is explicitly requested, so we
            # treat it as a standard model here (mirroring the M3 Fireworks entry).
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m2p7",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="MiniMaxAI/MiniMax-M2.7",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                reasoning_capable=True,
                supports_data_gen=True,
                reasoning_optional_for_structured_output=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="MiniMaxAI/MiniMax-M2.7",
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Minimax M2.5
    # OpenRouter accepts json_schema but M2.5 ignores the constraint;
    # json_instruction_and_object works because the simpler response_format:json_object
    # IS respected, and the schema is included in the prompt instructions.
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m2_5,
        friendly_name="Minimax M2.5",
        agent_notes=(
            "Description: An earlier model in the MiniMax M2 generation.\n"
            "Lineup: Below MiniMax M2.7 in the MiniMax progression.\n"
            "Superseded by: MiniMax M2.7, then M3.1 Flash."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m2.5",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                reasoning_capable=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m2p5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                reasoning_optional_for_structured_output=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="MiniMaxAI/MiniMax-M2.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                reasoning_capable=True,
                supports_data_gen=True,
                reasoning_optional_for_structured_output=True,
                parser=ModelParserID.optional_r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="MiniMaxAI/MiniMax-M2.5",
                structured_output_mode=StructuredOutputMode.json_instructions,
                parser=ModelParserID.optional_r1_thinking,
            ),
        ],
    ),
    # Minimax M2.1
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m2_1,
        friendly_name="Minimax M2.1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m2.1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m2p1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                reasoning_optional_for_structured_output=True,
            ),
        ],
    ),
    # Minimax M2
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m2,
        friendly_name="Minimax M2",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
                parser=ModelParserID.r1_thinking,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="MiniMaxAI/MiniMax-M2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                reasoning_capable=True,
                supports_data_gen=True,
                reasoning_optional_for_structured_output=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/minimax-m2",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                reasoning_optional_for_structured_output=True,
            ),
        ],
    ),
    # Minimax M1 80K
    KilnModel(
        family=ModelFamily.minimax,
        name=ModelName.minimax_m1_80k,
        friendly_name="Minimax M1",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="minimax/minimax-m1",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                r1_openrouter_options=True,
                require_openrouter_reasoning=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="MiniMaxAI/MiniMax-M1-80k",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # Pangu Pro MOE
    KilnModel(
        family=ModelFamily.pangu,
        name=ModelName.pangu_pro_moe_72b_a16b,
        friendly_name="Pangu Pro MOE 72B A16B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="ascend-tribe/pangu-pro-moe",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    # Bytedance Seed OSS 36B
    KilnModel(
        family=ModelFamily.bytedance,
        name=ModelName.bytedance_seed_oss_36b,
        friendly_name="ByteDance Seed OSS 36B",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="bytedance/seed-oss-36b-instruct",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="ByteDance-Seed/Seed-OSS-36B-Instruct",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                supports_function_calling=False,
                reasoning_optional_for_structured_output=True,
            ),
        ],
    ),
    # Bytedance Seed 1.6
    KilnModel(
        family=ModelFamily.bytedance,
        name=ModelName.bytedance_seed_1_6,
        friendly_name="ByteDance Seed 1.6",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="bytedance-seed/seed-1.6",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
            ),
        ],
    ),
    # Bytedance Seed 1.6 Flash
    KilnModel(
        family=ModelFamily.bytedance,
        name=ModelName.bytedance_seed_1_6_flash,
        friendly_name="ByteDance Seed 1.6 Flash",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="bytedance-seed/seed-1.6-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
            ),
        ],
    ),
    # Arcee AI Trinity Large Thinking
    KilnModel(
        family=ModelFamily.arcee,
        name=ModelName.arcee_trinity_large_thinking,
        friendly_name="Arcee Trinity Large (Thinking)",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="arcee-ai/trinity-large-thinking",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                supports_function_calling=True,
                reasoning_capable=True,
                require_openrouter_reasoning=True,
            ),
        ],
    ),
    # StepFun Step 5
    KilnModel(
        family=ModelFamily.stepfun,
        name=ModelName.stepfun_step5,
        friendly_name="StepFun Step 5",
        agent_notes=(
            "Description: StepFun's flagship model for agentic work, coding and professional tasks, a sparse mixture-of-experts model with 600B total and 27B active parameters.\n"
            "Lineup: StepFun's line includes Step3.7 Flash and Step 5. Step 5 is the higher tier and the full release after Step 5 Preview."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="stepfun/step-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=False,
                supports_data_gen=True,
                available_thinking_levels=CLAUDE_5_5_THINKING_LEVELS,
                default_thinking_level="medium",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="stepfun-ai/Step-5",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
        ],
    ),
    # StepFun Step 5 Preview
    KilnModel(
        family=ModelFamily.stepfun,
        name=ModelName.stepfun_step5_preview,
        friendly_name="StepFun Step 5 Preview",
        agent_notes=(
            "Description: StepFun's flagship preview model.\n"
            "Lineup: StepFun's line includes Step3.7 Flash and Step5 Preview. Step5 is the higher tier.\n"
            "Superseded by: StepFun Step 5, the full release of the same flagship tier."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="stepfun/step-5-preview",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=False,
                supports_data_gen=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                supports_vision=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="stepfun-ai/Step-5-Preview",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # StepFun Step 3.7 Flash
    KilnModel(
        family=ModelFamily.stepfun,
        name=ModelName.stepfun_step3_7_flash,
        friendly_name="StepFun Step 3.7 Flash",
        agent_notes=(
            "Description: StepFun's flash-tier model.\n"
            "Lineup: StepFun's line includes Step3.7 Flash and Step5 Preview. Flash is the budget tier."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="stepfun/step-3.7-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=True,
                supports_data_gen=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                supports_vision=True,
            ),
        ],
    ),
    # StepFun Step3 (deprecated)
    KilnModel(
        family=ModelFamily.stepfun,
        name=ModelName.stepfun_step3,
        friendly_name="StepFun Step3",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="stepfun-ai/step3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_function_calling=False,
                # image only is not sufficient for doc extraction
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                supports_vision=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="stepfun-ai/step3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=True,
                supports_function_calling=False,
                # image only is not sufficient for doc extraction
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                supports_vision=True,
            ),
        ],
    ),
    # MiMo-V2.6-Pro
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_6_pro,
        friendly_name="MiMo-V2.6-Pro",
        agent_notes=(
            "Description: Xiaomi's peak-capability open-weight model.\n"
            "Lineup: MiMo's ladder is Flash < Pro. V2.6 Pro replaced V2.5 Pro.\n"
            "Same weights: MiMo-V2.6-Pro-UltraSpeed is a faster hosted version.\n"
            "Strengths: Top open-weight model on several intelligence indices; strong at coding and agentic tasks."
        ),
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2.6-pro",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # MiMo-V2.6-Pro-UltraSpeed
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_6_pro_ultraspeed,
        friendly_name="MiMo-V2.6-Pro-UltraSpeed",
        agent_notes=(
            "Description: Speed-optimized serving of MiMo V2.6 Pro.\n"
            "Lineup: MiMo's ladder is Flash < Pro. UltraSpeed is a throughput variant of V2.6 Pro.\n"
            "Same weights: MiMo-V2.6-Pro is the standard version; UltraSpeed is a faster hosted version.\n"
            "Useful for: Not the fastest model overall, but the faster way to run MiMo-V2.6-Pro."
        ),
        tags=["top_fast"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2.6-pro-ultraspeed",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # MiMo-V2.6-Flash-MOPD
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_6_flash_mopd,
        friendly_name="MiMo-V2.6-Flash-MOPD",
        agent_notes=(
            "Description: An updated checkpoint of Xiaomi's MiMo-V2.6-Flash, a 309B-total, 15B-active MoE model, with an added multi-teacher on-policy distillation (MOPD) stage in post-training.\n"
            "Lineup: MiMo's ladder is Flash < Pro. MOPD is a separate checkpoint at the Flash level, with its own weights, so it is not a serving variant of MiMo-V2.6-Flash."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2.6-flash-mopd",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    # video
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                    # audio
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                ],
            ),
        ],
    ),
    # MiMo-V2.6-Flash
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_6_flash,
        friendly_name="MiMo-V2.6-Flash",
        agent_notes=(
            "Description: Xiaomi's budget open-weight model in the V2.6 generation.\n"
            "Lineup: MiMo's ladder is Flash < Pro. Flash is the entry tier. Replaced V2.5.\n"
            "Useful for: Budget multimodal tasks."
        ),
        tags=["current", "top_value"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2.6-flash",
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # MiMo-V2.5-Pro
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_5_pro,
        friendly_name="MiMo-V2.5-Pro",
        agent_notes=(
            "Description: Xiaomi's Pro-tier model in the MiMo V2.5 generation.\n"
            "Lineup: Below MiMo V2.6 Pro in the MiMo progression.\n"
            "Superseded by: MiMo V2.6 Pro, which is a massive improvement."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2.5-pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
        ],
    ),
    # MiMo-V2.5
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_5,
        friendly_name="MiMo-V2.5",
        agent_notes=(
            "Description: Xiaomi's base model in the MiMo V2.5 generation.\n"
            "Lineup: Below MiMo V2.6 Flash in the MiMo progression.\n"
            "Superseded by: MiMo V2.6 Flash, which is stronger."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2.5",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    # documents
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    # images
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # MiMo-V2-Pro
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_pro,
        friendly_name="MiMo-V2-Pro",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2-pro",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
        ],
    ),
    # MiMo-V2-Flash
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_flash,
        friendly_name="MiMo-V2-Flash",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2-flash",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
            ),
        ],
    ),
    # MiMo-V2-Omni
    KilnModel(
        family=ModelFamily.mimo,
        name=ModelName.mimo_v2_omni,
        friendly_name="MiMo-V2-Omni",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="xiaomi/mimo-v2-omni",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instruction_and_object,
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.thinking_machines,
        name=ModelName.inkling_2_small,
        friendly_name="Inkling 2 Small",
        agent_notes=(
            "Description: Thinking Machines' small multimodal reasoning model, the first model of the Inkling 2 generation.\n"
            "Lineup: Thinking Machines ships Inkling and a Small variant. Inkling 2 Small replaced Inkling Small.\n"
            "Deployment: Mixture of experts with 17B active parameters out of 594B total."
        ),
        editorial_notes="The first model of Thinking Machines' second Inkling generation (Apache 2.0). A 594B-parameter MoE (17B active) with image input, a 1M-token context and configurable reasoning.",
        tags=["current", "top_open"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="thinkingmachines/inkling-2-small",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=INKLING_2_SMALL_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="thinkingmachines/Inkling-2-Small",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/inkling-2-small",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.cloudflare,
                model_id="@cf/thinkingmachines/inkling-2-small",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=INKLING_2_SMALL_THINKING_LEVELS,
                default_thinking_level="high",
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.thinking_machines,
        name=ModelName.inkling_2_mini,
        friendly_name="Inkling 2 Mini",
        editorial_notes="The smallest model of Thinking Machines' Inkling 2 generation (open weights). A 26.4B-parameter looped MoE (3.4B active) with image input, a 1M-token context and configurable reasoning.",
        agent_notes=(
            "Description: Thinking Machines' smallest open-weight multimodal model in the Inkling 2 generation, a looped MoE transformer whose middle layers run three times.\n"
            "Lineup: Inkling 2 sizes are Mini < Small. Mini is a new size class with no Inkling 1 counterpart."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="thinkingmachines/inkling-2-mini",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=INKLING_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/inkling-2-mini",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
        ],
    ),
    # Inkling (Thinking Machines)
    KilnModel(
        family=ModelFamily.thinking_machines,
        name=ModelName.inkling,
        friendly_name="Inkling",
        editorial_notes="Thinking Machines' first open-weights foundation model (Apache 2.0). A 975B-parameter MoE (41B active) with configurable reasoning.",
        agent_notes=(
            "Description: Thinking Machines' reasoning model for coding tasks.\n"
            "Lineup: Inkling has a base and small variant. This is the full-size model."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="thinkingmachines/inkling",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=INKLING_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="thinkingmachines/Inkling",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/inkling",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.thinking_machines,
        name=ModelName.inkling_small,
        friendly_name="Inkling Small",
        editorial_notes="The smaller sibling of Thinking Machines' Inkling (Apache 2.0). A 276B-parameter MoE (12B active) with image and audio input and configurable reasoning.",
        agent_notes=(
            "Description: Smaller variant of Inkling for lighter workloads.\n"
            "Lineup: Below Inkling in size and capability.\n"
            "Superseded by: Inkling 2 Small, which scores far higher on Artificial Analysis (index 31 vs 10)."
        ),
        tags=[],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="thinkingmachines/inkling-small",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=INKLING_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.MP3,
                    KilnMimeType.WAV,
                ],
            ),
        ],
    ),
    # Fugu Max
    KilnModel(
        family=ModelFamily.sakana,
        name=ModelName.fugu_max,
        friendly_name="Fugu Max",
        editorial_notes="Sakana's largest Fable-tier model from Japan. A learned multi-agent orchestrator that routes across a pool of models, including recursive instances of itself. 1M context, with vision and configurable reasoning.",
        agent_notes=(
            "Description: Sakana AI's multi-agent orchestration model.\n"
            "Lineup: Sakana's ladder is Max < Ultra. Max is a lighter alternative to Ultra."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="sakana/fugu-max",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=FUGU_ULTRA_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="xhigh",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Fugu Ultra v2
    KilnModel(
        family=ModelFamily.sakana,
        name=ModelName.fugu_ultra_v2,
        friendly_name="Fugu Ultra v2",
        editorial_notes="The second generation of Sakana's Fugu Ultra, a Fable-tier model from Japan. A learned multi-agent orchestrator that routes across a pool of models, including recursive instances of itself. 1M context, with vision and configurable reasoning.",
        agent_notes=(
            "Description: Sakana AI's peak-capability orchestration model.\n"
            "Lineup: Sakana's ladder is Max < Ultra. Ultra v2 replaced Ultra.\n"
            "Strengths: Strong agentic benchmarks through multi-agent orchestration."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="sakana/fugu-ultra-v2",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=FUGU_ULTRA_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="xhigh",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Fugu Ultra
    KilnModel(
        family=ModelFamily.sakana,
        name=ModelName.fugu_ultra,
        friendly_name="Fugu Ultra",
        editorial_notes="Sakana's Fable-tier model from Japan. A learned multi-agent orchestrator that routes across a pool of models, including recursive instances of itself. 1M context, with vision and configurable reasoning.",
        agent_notes=(
            "Description: An earlier version of Sakana's Ultra-tier model.\n"
            "Lineup: Sakana's ladder is Max < Ultra.\n"
            "Superseded by: Fugu Ultra v2, which improves on coding and agentic tasks."
        ),
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="sakana/fugu-ultra",
                supports_structured_output=True,
                supports_data_gen=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=FUGU_ULTRA_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="xhigh",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    # Jev 1.13
    KilnModel(
        family=ModelFamily.jev,
        name=ModelName.jev_1_13,
        friendly_name="Jev 1.13",
        model_type=MODEL_TYPE_DECISION,
        editorial_notes="TypeSafe AI's decision model. No text generation: it answers a fixed set of typed questions about its input, returning a probability distribution for each. Only runs tasks whose output schema is enums, booleans, bounded integers, or numbers from 0 to 1.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.typesafe,
                model_id="jev-1.13.0",
                adapter=ModelAdapterId.jev,
                supports_structured_output=True,
                supports_data_gen=False,
                supports_logprobs=False,
                supports_function_calling=False,
                structured_output_mode=StructuredOutputMode.json_schema,
            ),
        ],
    ),
    # LFM 2.5 24B A2B
    KilnModel(
        family=ModelFamily.liquid,
        name=ModelName.lfm_2_5_24b_a2b,
        friendly_name="LFM 2.5 24B A2B",
        editorial_notes="Liquid AI's open-weights MoE reasoning model (24B total, about 2B active), built for tool-calling agents and on-device use. Text only, 128K context.",
        agent_notes=(
            "Description: Liquid's reasoning model with very low active parameters.\n"
            "Lineup: Liquid's model line. This is their 24B/2B-active reasoning model.\n"
            "Deployment: MoE with only 2B active parameters; runs on lightweight hardware."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="liquid/lfm-2.5-24b-a2b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # Beam 1.0
    KilnModel(
        family=ModelFamily.reflection,
        name=ModelName.beam_1_0,
        friendly_name="Beam 1.0",
        editorial_notes="Reflection's open-weights MoE reasoning model (501B total, 23B active), built for coding and long-horizon agentic work. Text only, 1M context.",
        agent_notes=(
            "Description: Reflection AI's MoE model.\n"
            "Lineup: Reflection AI's first major model release.\n"
            "Deployment: MoE with 501B total and 23B active parameters."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="reflection/beam-1.0-501b-a23b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="reflection/Beam-1.0-501B-A23B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # Glimpse
    KilnModel(
        family=ModelFamily.elorian,
        name=ModelName.glimpse,
        friendly_name="Glimpse",
        editorial_notes="Elorian's multimodal visual reasoning model, built for understanding images and video. 256K context.",
        agent_notes=(
            "Description: Elorian's multimodal reasoning model.\n"
            "Lineup: Elorian's model line. Competes at the mid-tier level."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="elorian/glimpse",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.MP4,
                    KilnMimeType.MOV,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="elorian-labs/glimpse-1.0",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Xing 4.0 29B A4B
    KilnModel(
        family=ModelFamily.xingchen,
        name=ModelName.xing_4_0_29b_a4b,
        friendly_name="Xing 4.0 29B A4B",
        editorial_notes="China Telecom TeleAI's open-weights MoE model (29B total, 4B active), the successor to TeleChat. Text only.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.siliconflow_cn,
                model_id="XingChenAGI/Xing4.0-29B",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
            ),
        ],
    ),
    # Ling 3.2 Air
    KilnModel(
        family=ModelFamily.ling,
        name=ModelName.ling_3_2_air,
        friendly_name="Ling 3.2 Air",
        agent_notes=(
            "Description: InclusionAI's open-weight native multimodal model in the 3.2 generation, a hybrid-linear mixture-of-experts model built for reasoning, workflow automation and document understanding.\n"
            "Lineup: Air is a separate line from Ling 3.1 Flash. The LingSante models are InclusionAI's medical line."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="inclusionai/ling-3.2-air",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                multimodal_capable=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="inclusionAI/Ling-3.2-air",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=False,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
            ),
        ],
    ),
    # Ling 3.1 Flash
    KilnModel(
        family=ModelFamily.ling,
        name=ModelName.ling_3_1_flash,
        friendly_name="Ling 3.1 Flash",
        editorial_notes="inclusionAI's hybrid-reasoning MoE model (560B total, 25B active). Text only, 256K context.",
        agent_notes=(
            "Description: InclusionAI's efficient open-weight flash model.\n"
            "Lineup: InclusionAI's flash-tier model.\n"
            "Useful for: Budget tasks at high volume."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="inclusionai/ling-3.1-flash",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # LingSante 3.1 Air VL
    KilnModel(
        family=ModelFamily.ling,
        name=ModelName.lingsante_3_1_air_vl,
        friendly_name="LingSante 3.1 Air VL",
        editorial_notes="inclusionAI's medical vision-language MoE model (124B total, 5.5B active). Text and image input, 128K context.",
        agent_notes=(
            "Description: InclusionAI's medical vision-language model in the 3.1 generation.\n"
            "Lineup: LingSante is InclusionAI's medical line, separate from the general-purpose Ling models such as Ling 3.1 Flash."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="inclusionai/lingsante-3.1-air-vl",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_vision=True,
                supports_doc_extraction=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.inception,
        name=ModelName.mercury_3,
        friendly_name="Mercury 3",
        editorial_notes="Inception's diffusion-based language model, built for low-latency agentic workflows. Text only, 1M context.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="inception/mercury-3",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    # Ternary Bonsai 2 9B
    KilnModel(
        family=ModelFamily.prismml,
        name=ModelName.ternary_bonsai_2_9b,
        friendly_name="Ternary Bonsai 2 9B",
        editorial_notes="PrismML's compact open-weights model with ternary weights, built on Qwen 3.5 9B. Text and image input, 256K context.",
        agent_notes=(
            "Description: PrismML's 9B model using ternary quantization.\n"
            "Lineup: PrismML's research-oriented model.\n"
            "Deployment: Ternary quantization gives a very small memory footprint for its parameter count."
        ),
        tags=["current", "top_on_device"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="prism-ml/ternary-bonsai-2-9b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
                multimodal_requires_pdf_as_image=True,
            ),
        ],
    ),
    # Ultramarine 1 Flash
    KilnModel(
        family=ModelFamily.paper_instruments,
        name=ModelName.ultramarine_1_flash,
        friendly_name="Ultramarine 1 Flash",
        editorial_notes="Paper Instruments' model for professional knowledge work, post-trained from GLM 5.3 Flash. 1M context.",
        providers=[
            KilnModelProvider(
                name=ModelProviderName.fireworks_ai,
                model_id="accounts/fireworks/models/ultramarine-1-flash-us",
                structured_output_mode=StructuredOutputMode.json_instructions,
                reasoning_capable=False,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.ricursive,
        name=ModelName.ripple_65b_preview,
        friendly_name="Ripple 65B Preview",
        editorial_notes="ricursiveAI's 65B preview model with native tool calling. Text only, 1M context.",
        agent_notes=(
            "Description: Ricursive AI's 65B preview model.\n"
            "Lineup: Ricursive's first public model release."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="ricursiveai/ripple-65b-preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.together_ai,
                model_id="ricursive-ai/Ripple-65B-Preview",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.nex,
        name=ModelName.nex_n2_6,
        friendly_name="Nex N2.6",
        editorial_notes="Nex AGI's agentic model, post-trained from GLM 5.3 Flash (about 321B parameters) for tool use, computer use and long-horizon tasks. Text and image input.",
        agent_notes=("Description: Nex AGI's model.\nLineup: Nex AGI's model line."),
        tags=[],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="nex-agi/nex-n2.6",
                deprecated=True,
                structured_output_mode=StructuredOutputMode.json_schema,
                available_thinking_levels=NEX_N2_6_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                supports_data_gen=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_mime_types=[
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.motif,
        name=ModelName.motif_3,
        friendly_name="Motif 3",
        editorial_notes="Motif Technologies' 314B mixture-of-experts model (13.2B active), multilingual for English and Korean, with optional reasoning. Text only, no tool calling.",
        agent_notes=(
            "Description: Motif Technologies' model.\nLineup: Motif's model line."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="motif-technologies/motif-3",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.kt,
        name=ModelName.midm_k_3_0_pro,
        friendly_name="Mi:dm K 3.0 Pro",
        editorial_notes="KT's 120B mixture-of-experts reasoning model (12B active), with a hybrid Mamba, MoE and attention architecture. Text only, no tool calling.",
        agent_notes=(
            "Description: KT's Mi:dm K 3.0 Pro for analysis and coding.\n"
            "Lineup: KT's model line."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="kt/midm-k-3.0-pro",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                supports_function_calling=False,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.radixark,
        name=ModelName.daisyrose_27b,
        friendly_name="DaisyRose 27B",
        editorial_notes="RadixArk's open-weight multimodal reasoning model, trained from Qwen 3.8 27B with reinforcement learning on long-horizon agent tasks only.",
        agent_notes=(
            "Description: RadixArk's open-weight multimodal reasoning model, trained from Qwen 3.8 27B with reinforcement learning only, on long-horizon agent tasks.\n"
            "Lineup: RadixArk's first public model. Same size class as its base, Qwen 3.8 27B."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="radixark/daisyrose-27b",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=DAISYROSE_27B_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="xhigh",
                openrouter_reasoning_object=True,
                multimodal_capable=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="RadixArk/DaisyRose-27B",
                structured_output_mode=StructuredOutputMode.json_instructions,
                multimodal_capable=True,
                supports_vision=True,
                multimodal_mime_types=[
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.upstage,
        name=ModelName.solar_mini_4_5_preview,
        friendly_name="Solar Mini 4.5 Preview",
        agent_notes=(
            "Description: Upstage's compact model, a 35B-total, 3B-active mixture-of-experts model, released as a preview.\n"
            "Lineup: Upstage's ladder is Solar Mini < Solar Pro. Solar Mini 4.5 follows Solar Mini 4, which Kiln does not list."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="upstage/solar-mini-4-5",
                structured_output_mode=StructuredOutputMode.json_schema,
                supports_data_gen=True,
                available_thinking_levels=SOLAR_MINI_4_5_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="medium",
                openrouter_reasoning_object=True,
            ),
        ],
    ),
    # Amazon Ergo 1.0
    KilnModel(
        family=ModelFamily.amazon,
        name=ModelName.amazon_ergo_1_0,
        friendly_name="Amazon Ergo 1.0",
        agent_notes=(
            "Description: Amazon's open-weight agentic reasoning model for enterprise agents and software development, a mixture-of-experts model with 1.1T total and 55B active parameters.\n"
            "Lineup: The first Ergo model. Kiln does not list Amazon's Nova models."
        ),
        tags=["current"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="amazon/ergo-1.0",
                structured_output_mode=StructuredOutputMode.json_schema,
                reasoning_capable=False,
                supports_data_gen=True,
            ),
            KilnModelProvider(
                name=ModelProviderName.featherless_ai,
                model_id="Amazon-FMR/Ergo",
                structured_output_mode=StructuredOutputMode.json_instructions,
                supports_data_gen=True,
                # Featherless doesn't advertise tool_use for this model
                supports_function_calling=False,
            ),
        ],
    ),
    KilnModel(
        family=ModelFamily.subquadratic,
        name=ModelName.subq_savant_1_5,
        friendly_name="SubQ Savant 1.5",
        agent_notes=(
            "Description: Subquadratic's long-context reasoning model, for tracing dependencies across codebases, answering questions over large document collections and multi-step tool use.\n"
            "Lineup: Replaced SubQ Savant 1.4, which Kiln does not list. Subquadratic's SubQ Snap models are decision models, a separate line."
        ),
        tags=["current", "top_value"],
        providers=[
            KilnModelProvider(
                name=ModelProviderName.openrouter,
                model_id="subquadratic/subq-savant-1.5",
                structured_output_mode=StructuredOutputMode.json_schema,
                # LiteLLM rewrites reasoning_effort="max" to "xhigh" for OpenRouter,
                # so the effort goes in the reasoning object.
                openrouter_reasoning_object=True,
                available_thinking_levels=MUSE_EMBER_OPENROUTER_THINKING_LEVELS,
                default_thinking_level="high",
                supports_data_gen=True,
                supports_doc_extraction=True,
                supports_vision=True,
                multimodal_capable=True,
                multimodal_requires_pdf_as_image=True,
                multimodal_mime_types=[
                    KilnMimeType.PDF,
                    KilnMimeType.TXT,
                    KilnMimeType.MD,
                    KilnMimeType.JPG,
                    KilnMimeType.PNG,
                ],
            ),
        ],
    ),
]


def get_model_by_name(name: ModelName) -> KilnModel:
    for model in built_in_models:
        if model.name == name:
            return model
    raise ValueError(f"Model {name} not found in the list of built-in models")


def built_in_models_from_provider(
    provider_name: ModelProviderName, model_name: str
) -> KilnModelProvider | None:
    for model in built_in_models:
        if model.name == model_name:
            for p in model.providers:
                if p.name == provider_name:
                    return p
    return None


def default_structured_output_mode_for_model_provider(
    model_name: str,
    provider: ModelProviderName,
    default: StructuredOutputMode = StructuredOutputMode.default,
    disallowed_modes: List[StructuredOutputMode] = [],
) -> StructuredOutputMode:
    """
    We don't expose setting this manually in the UI, so pull a recommended mode from ml_model_list
    """
    try:
        # Convert string to ModelName enum
        model_name_enum = ModelName(model_name)
        model = get_model_by_name(model_name_enum)
    except (ValueError, KeyError):
        # If model not found, return default
        return default

    # Find the provider within the model's providers
    for model_provider in model.providers:
        if model_provider.name == provider:
            mode = model_provider.structured_output_mode
            if mode not in disallowed_modes:
                return mode

    # If provider not found, return default
    return default


def default_thinking_level_for_model_provider(
    model_name: str,
    provider: ModelProviderName,
) -> str | None:
    try:
        model_name_enum = ModelName(model_name)
        model = get_model_by_name(model_name_enum)
    except (ValueError, KeyError):
        return None

    for model_provider in model.providers:
        if model_provider.name == provider:
            return model_provider.default_thinking_level

    return None
