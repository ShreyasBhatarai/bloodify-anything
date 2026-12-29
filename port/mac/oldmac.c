/* The only C in the port. Needed only to run it on a Mac older than macOS 14.4; Linux and newer Macs do not use it.
 *
 * What it does: gives a program built by Blood 0.0.25 the four functions os_sync_wait_on_address,
 * os_sync_wait_on_address_with_timeout, os_sync_wake_by_address_any and os_sync_wake_by_address_all. Blood's own
 * runtime calls them for its locks, and Apple's library has them only since 14.4. Each one passes its arguments on
 * to __ulock_wait, __ulock_wait2 or __ulock_wake, which older systems have (macOS 10.12, __ulock_wait2: 11).
 * It holds nothing of Bloodify itself. Contract as Apple's: wait returns >= 0, or -1 with errno; wake returns 0, or
 * -1 with errno (ENOENT: nobody waits).
 *
 * Why not in Blood (tried on 2026-12-29 with 0.0.25): a Blood function exported under such a name is dropped if the
 * program does not call it, and refused if it does: "export symbol collides with a global the unit route's own
 * writers own: @os_sync_wait_on_address". A separate Blood library is no way out: --emit staticlib is refused for
 * macos-x64. */
#include <errno.h>
#include <stddef.h>
#include <stdint.h>

extern int __ulock_wait(uint32_t operation, void *addr, uint64_t value, uint32_t timeout_us);
extern int __ulock_wait2(uint32_t operation, void *addr, uint64_t value, uint64_t timeout_ns, uint64_t value2);
extern int __ulock_wake(uint32_t operation, void *addr, uint64_t wake_value);

enum { COMPARE_AND_WAIT = 1, COMPARE_AND_WAIT64 = 5, WAKE_ALL = 0x100 };

static int op(size_t size) { return size == 8 ? COMPARE_AND_WAIT64 : size == 4 ? COMPARE_AND_WAIT : 0; }

int os_sync_wait_on_address(void *addr, uint64_t value, size_t size, uint32_t flags) {
    if (!op(size) || flags) { errno = EINVAL; return -1; }  /* flags: memory shared between processes; not supported */
    return __ulock_wait(op(size), addr, value, 0);
}

int os_sync_wake_by_address_all(void *addr, size_t size, uint32_t flags) {
    if (!op(size) || flags) { errno = EINVAL; return -1; }
    return __ulock_wake(op(size) | WAKE_ALL, addr, 0);
}

int os_sync_wait_on_address_with_timeout(void *addr, uint64_t value, size_t size, uint32_t flags,
                                         uint32_t clock, uint64_t timeout_ns) {
    (void)clock;  /* the only clock there is: mach absolute time */
    if (!op(size) || flags || !timeout_ns) { errno = EINVAL; return -1; }  /* 0 would mean "for ever" below */
    return __ulock_wait2(op(size), addr, value, timeout_ns, 0);
}

int os_sync_wake_by_address_any(void *addr, size_t size, uint32_t flags) {
    if (!op(size) || flags) { errno = EINVAL; return -1; }
    return __ulock_wake(op(size), addr, 0);
}
