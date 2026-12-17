#include "rocksdb/comparator.h"
#include "rocksdb/env.h"
#include <stdexcept>
#include "python_callback.hpp"

using std::string;
using rocksdb::Comparator;
using rocksdb::Slice;
using rocksdb::Logger;

namespace py_rocks {
    class ComparatorWrapper: public Comparator {
        public:
            typedef int (*compare_func)(
                void*,
                Logger*,
                string&,
                const Slice&,
                const Slice&);

            ComparatorWrapper(
                string name,
                void* compare_context,
                compare_func compare_callback):
                    name(name),
                    compare_context(compare_context),
                    compare_callback(compare_callback)
            {
                // Constructed from Cython with the GIL held; safe to incref.
                Py_XINCREF((PyObject*)this->compare_context);
            }

            ~ComparatorWrapper() override {
                pyrocks_decref_context(this->compare_context);
            }

            // Owns a Python reference; forbid copying so an accidental
            // value-copy cannot double-decref. RocksDB only ever holds this by
            // pointer.
            ComparatorWrapper(const ComparatorWrapper&) = delete;
            ComparatorWrapper& operator=(const ComparatorWrapper&) = delete;

            int Compare(const Slice& a, const Slice& b) const override {
                CallbackScope scope;
                string error_msg;
                int val;

                val = this->compare_callback(
                    this->compare_context,
                    this->info_log.get(),
                    error_msg,
                    a,
                    b);

                if (error_msg.size()) {
                    throw std::runtime_error(error_msg.c_str());
                }
                return val;
            }

            const char* Name() const override {
                return this->name.c_str();
            }

            void FindShortestSeparator(string*, const Slice&) const override {}
            void FindShortSuccessor(string*) const override {}

            void set_info_log(std::shared_ptr<Logger> info_log) {
                this->info_log = info_log;
            }

        private:
            string name;
            void* compare_context;
            compare_func compare_callback;
            std::shared_ptr<Logger> info_log;
    };
}
