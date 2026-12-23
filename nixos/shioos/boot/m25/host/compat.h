// SPDX-License-Identifier: MIT
#pragma once
#define _GNU_SOURCE
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <malloc.h>
#include <sys/types.h>
#include <linux/types.h>
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__ || __SIZEOF_POINTER__ != 8
#error This host adapter is only tested on 64-bit little-endian Linux.
#endif
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64, lbaint_t;
struct blk_desc {unsigned blksz,log2blksz;};
struct disk_partition {lbaint_t start,size; unsigned blksz;};
struct ylp_sm8850_state;struct ylp_sm8850_ops;
struct fs_dir_stream {int unused;};
struct fs_dirent {char name[256]; unsigned type,access_time,create_time,change_time; uint64_t size;};
#define FS_DIRENT_NAME_LEN 256
#define FS_DT_DIR 4
#define FS_DT_REG 8
#define FS_DT_LNK 10
#define le16_to_cpu(x) (x)
#define le32_to_cpu(x) (x)
#define __le32_to_cpu(x) (x)
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define lldiv(a,b) ((a)/(b))
#define __aligned(n) __attribute__((aligned(n)))
#define ARCH_DMA_MINALIGN 64
#define ALLOC_CACHE_ALIGN_BUFFER(t,n,s) t n[(s)] __aligned(64)
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define LBAFU "%" PRIu64
#define log_debug(...) ((void)0)
#define debug(...) ((void)0)
#define log_err(...) fprintf(stderr,__VA_ARGS__)
#define kzalloc(n,f) calloc(1,(n))
#define CHUNKSZ_SHA256 65536
void sha256_csum_wd(const void *,size_t,u8 *,size_t);
lbaint_t blk_dread(struct blk_desc *,lbaint_t,lbaint_t,void *);
lbaint_t blk_dwrite(struct blk_desc *,lbaint_t,lbaint_t,const void *);
int fs_devread(struct blk_desc *,struct disk_partition *,lbaint_t,int,int,char*);
void rtc_to_tm(unsigned int, unsigned int *);
