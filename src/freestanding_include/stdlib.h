#ifndef QS_FREESTANDING_STDLIB_H
#define QS_FREESTANDING_STDLIB_H
#include <stddef.h>
void *malloc(size_t size);
void *calloc(size_t count, size_t size);
void *realloc(void *ptr, size_t size);
void free(void *ptr);
int abs(int x);
#endif
