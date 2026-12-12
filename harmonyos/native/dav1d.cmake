# dav1d (AV1 decoder) for the HarmonyOS installer: AVIF map chunks -> JPEG on first launch.
# dav1d builds with meson upstream; hvigor only runs CMake, so this lists the sources directly.
# Only 8-bit (the art pack's AVIF is 8-bit 4:4:4), aarch64 NEON assembly, no dotprod/i8mm/SVE.
# Pinned: 3rd/dav1d at tag 1.5.1.

set(DAV1D_DIR ${PAL_ROOT}/3rd/dav1d)
set(DAV1D_GEN ${CMAKE_CURRENT_BINARY_DIR}/dav1d_gen)
file(MAKE_DIRECTORY ${DAV1D_GEN}/include/dav1d)

file(WRITE ${DAV1D_GEN}/config.h "
#pragma once
#define ARCH_AARCH64 1
#define ARCH_ARM 0
#define ARCH_X86 0
#define ARCH_X86_32 0
#define ARCH_X86_64 0
#define ARCH_PPC64LE 0
#define ARCH_RISCV 0
#define ARCH_RV32 0
#define ARCH_RV64 0
#define ARCH_LOONGARCH 0
#define ARCH_LOONGARCH32 0
#define ARCH_LOONGARCH64 0
#define CONFIG_8BPC 1
#define CONFIG_16BPC 0
#define CONFIG_LOG 0
#define CONFIG_MACOS_KPERF 0
#define ENDIANNESS_BIG 0
#define HAVE_ASM 1
#define TRIM_DSP_FUNCTIONS 1
#define HAVE_AS_FUNC 0
#define HAVE_AS_ARCH_DIRECTIVE 1
#define AS_ARCH_LEVEL armv8-a
#define HAVE_AS_ARCHEXT_DOTPROD_DIRECTIVE 0
#define HAVE_AS_ARCHEXT_I8MM_DIRECTIVE 0
#define HAVE_AS_ARCHEXT_SVE_DIRECTIVE 0
#define HAVE_AS_ARCHEXT_SVE2_DIRECTIVE 0
#define HAVE_DOTPROD 0
#define HAVE_I8MM 0
#define HAVE_SVE 0
#define HAVE_SVE2 0
#define HAVE_CLOCK_GETTIME 1
#define HAVE_POSIX_MEMALIGN 1
#define HAVE_MEMALIGN 1
#define HAVE_ALIGNED_ALLOC 1
#define HAVE_DLSYM 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_UNISTD_H 1
#define HAVE_IO_H 0
#define HAVE_PTHREAD_NP_H 0
#define HAVE_GETAUXVAL 1
#define HAVE_ELF_AUX_INFO 0
#define HAVE_PTHREAD_GETAFFINITY_NP 0
#define HAVE_PTHREAD_SETAFFINITY_NP 0
#define HAVE_PTHREAD_SETNAME_NP 1
#define HAVE_PTHREAD_SET_NAME_NP 0
#define HAVE_C11_GENERIC 1
")
file(WRITE ${DAV1D_GEN}/vcs_version.h "#define DAV1D_VERSION \"1.5.1\"\n")

set(DAV1D_C
  cdf.c cpu.c ctx.c data.c decode.c dequant_tables.c getbits.c intra_edge.c itx_1d.c lf_mask.c lib.c log.c
  mem.c msac.c obu.c pal.c picture.c qm.c ref.c refmvs.c scan.c tables.c thread_task.c warpmv.c wedge.c
  arm/cpu.c)
set(DAV1D_TMPL
  cdef_apply_tmpl.c cdef_tmpl.c fg_apply_tmpl.c filmgrain_tmpl.c ipred_prepare_tmpl.c ipred_tmpl.c itx_tmpl.c
  lf_apply_tmpl.c loopfilter_tmpl.c looprestoration_tmpl.c lr_apply_tmpl.c mc_tmpl.c recon_tmpl.c)
set(DAV1D_ASM
  itx.S looprestoration_common.S msac.S refmvs.S
  cdef.S filmgrain.S ipred.S loopfilter.S looprestoration.S mc.S mc_dotprod.S)
list(TRANSFORM DAV1D_C PREPEND ${DAV1D_DIR}/src/)
list(TRANSFORM DAV1D_TMPL PREPEND ${DAV1D_DIR}/src/)
list(TRANSFORM DAV1D_ASM PREPEND ${DAV1D_DIR}/src/arm/64/)

add_library(dav1d_bitdepth_8 OBJECT ${DAV1D_TMPL})
target_compile_definitions(dav1d_bitdepth_8 PRIVATE BITDEPTH=8)

add_library(dav1d STATIC ${DAV1D_C} ${DAV1D_ASM} $<TARGET_OBJECTS:dav1d_bitdepth_8>)
foreach(t dav1d dav1d_bitdepth_8)
  target_include_directories(${t} PRIVATE ${DAV1D_GEN} ${DAV1D_DIR} ${DAV1D_DIR}/include ${DAV1D_DIR}/src)
  target_compile_options(${t} PRIVATE -std=c11 -O2 -fvisibility=hidden -Wno-unused-parameter
    -D_GNU_SOURCE -D_FILE_OFFSET_BITS=64)
  set_target_properties(${t} PROPERTIES POSITION_INDEPENDENT_CODE ON)
endforeach()
set_source_files_properties(${DAV1D_ASM} PROPERTIES LANGUAGE ASM)
target_include_directories(dav1d PUBLIC ${DAV1D_DIR}/include)
