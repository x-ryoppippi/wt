#include <errno.h>
#include <fcntl.h>
#include <fts.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <sys/attr.h>
#include <sys/clonefile.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <unistd.h>

// The kernel packs an attribute result on four-byte boundaries.
struct result {
  uint32_t length;
  attribute_set_t returned;
  off_t bytes;
} __attribute__((packed, aligned(4)));

static int measure(const char *path, uint64_t *total) {
  struct attrlist attrs = {.bitmapcount = ATTR_BIT_MAP_COUNT,
                           .commonattr = ATTR_CMN_RETURNED_ATTRS,
                           .forkattr = ATTR_CMNEXT_PRIVATESIZE};
  struct result data = {0};
  if (getattrlist(path, &attrs, &data, sizeof data,
                  FSOPT_ATTR_CMN_EXTENDED | FSOPT_NOFOLLOW) ||
      data.length != sizeof data ||
      !(data.returned.forkattr & ATTR_CMNEXT_PRIVATESIZE) || data.bytes < 0 ||
      UINT64_MAX - *total < (uint64_t)data.bytes)
    return -1;
  *total += (uint64_t)data.bytes;
  return 0;
}

static int private_bytes(char **paths) {
  struct statfs volume;
  if (paths[0][0] != '/' || statfs(paths[0], &volume) ||
      strcmp(volume.f_fstypename, "apfs"))
    return 1;
  FTS *tree = fts_open(paths, FTS_PHYSICAL | FTS_NOCHDIR | FTS_XDEV, NULL);
  if (!tree)
    return 1;
  uint64_t total = 0;
  int failed = 0;
  for (;;) {
    errno = 0;
    FTSENT *e = fts_read(tree);
    if (!e) {
      failed = errno != 0;
      break;
    }
    if ((e->fts_level == 0 && e->fts_info != FTS_D && e->fts_info != FTS_DP) ||
        e->fts_info == FTS_ERR || e->fts_info == FTS_DNR ||
        e->fts_info == FTS_NS || e->fts_info == FTS_DC ||
        (e->fts_info == FTS_F && e->fts_statp->st_nlink == 1 &&
         measure(e->fts_accpath, &total))) {
      failed = 1;
      break;
    }
  }
  if (fts_close(tree) || failed)
    return 1;
  printf("%" PRIu64 "\n", total);
  return 0;
}

static int clone_directory(const char *source, const char *destination,
                           const char *name) {
  if (source[0] != '/' || destination[0] != '/' || !*name ||
      strchr(name, '/') || !strcmp(name, ".") || !strcmp(name, ".."))
    return 1;
  const int flags = O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY;
  int from = open(source, flags);
  if (from < 0)
    return 1;
  int to = open(destination, flags);
  struct statfs volume;
  int failed = to < 0 || fstatfs(from, &volume) ||
               strcmp(volume.f_fstypename, "apfs") ||
               fclonefileat(from, to, name, CLONE_NOOWNERCOPY);
  close(from);
  if (to >= 0)
    close(to);
  return failed;
}

int main(int argc, char **argv) {
  if (argc == 3 && !strcmp(argv[1], "private-bytes"))
    return private_bytes(argv + 2);
  if (argc == 5 && !strcmp(argv[1], "clone"))
    return clone_directory(argv[2], argv[3], argv[4]);
  return 1;
}
