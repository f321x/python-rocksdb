#pragma once

// What the wrappers that call back into Python have in common.

#include <Python.h>

namespace py_rocks {
    // Marks the calling thread, for as long as an instance exists, as running
    // Python code on behalf of RocksDB. RocksDB does that from its own
    // threads, and in part with its DB mutex held. A Python object that gets
    // garbage collected in the meantime therefore must not call into RocksDB:
    // its finalizer asks active() and postpones the teardown (see "Garbage
    // collection" in _rocksdb.pyx).
    class CallbackScope {
        public:
            CallbackScope() { ++depth(); }
            ~CallbackScope() { --depth(); }

            CallbackScope(const CallbackScope&) = delete;
            CallbackScope& operator=(const CallbackScope&) = delete;

            static bool active() { return depth() > 0; }

        private:
            static int& depth() {
                static thread_local int depth = 0;
                return depth;
            }
    };
}

// Release a borrowed Python callback context held by a trampoline wrapper. The
// wrappers Py_INCREF their context in the constructor so the Python object
// cannot be torn down while RocksDB might still invoke the callback
// (out-of-order interpreter finalization, or a background subcompaction
// holding the only reference). The matching decref must hold a thread-state, so
// we ensure the GIL; we skip it during interpreter finalization, where
// re-attaching a thread-state is unsafe and a leaked ref is harmless.
static inline void pyrocks_decref_context(void* ctx) {
    if (ctx == nullptr) return;
#if PY_VERSION_HEX >= 0x030D0000
    if (Py_IsFinalizing()) return;
#else
    if (_Py_IsFinalizing()) return;
#endif
    // RocksDB destroys a wrapper wherever it drops the last reference to it.
    py_rocks::CallbackScope scope;
    PyGILState_STATE gstate = PyGILState_Ensure();
    Py_DECREF((PyObject*)ctx);
    PyGILState_Release(gstate);
}
