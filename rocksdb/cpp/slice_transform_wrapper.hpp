#include <string>
#include "rocksdb/slice_transform.h"
#include "rocksdb/env.h"
#include <stdexcept>
#include "python_callback.hpp"

using std::string;
using rocksdb::SliceTransform;
using rocksdb::Slice;
using rocksdb::Logger;

namespace py_rocks {
    class SliceTransformWrapper: public SliceTransform {
        public:
            typedef Slice (*transform_func)(
                void*,
                Logger*,
                string&,
                const Slice&);

            typedef bool (*in_domain_func)(
                void*,
                Logger*,
                string&,
                const Slice&);

            SliceTransformWrapper(
                string name,
                void* ctx,
                transform_func transform_callback,
                in_domain_func in_domain_callback):
                    name(name),
                    ctx(ctx),
                    transform_callback(transform_callback),
                    in_domain_callback(in_domain_callback)
            {
                Py_XINCREF((PyObject*)this->ctx);
            }

            ~SliceTransformWrapper() override {
                pyrocks_decref_context(this->ctx);
            }

            // Owns a Python reference; forbid copying (held only by shared_ptr).
            SliceTransformWrapper(const SliceTransformWrapper&) = delete;
            SliceTransformWrapper& operator=(const SliceTransformWrapper&) = delete;

            const char* Name() const override {
                return this->name.c_str();
            }

            Slice Transform(const Slice& src) const override {
                CallbackScope scope;
                string error_msg;
                Slice val;

                val = this->transform_callback(
                    this->ctx,
                    this->info_log.get(),
                    error_msg,
                    src);

                if (error_msg.size()) {
                    throw std::runtime_error(error_msg.c_str());
                }
                return val;
            }

            bool InDomain(const Slice& src) const override {
                CallbackScope scope;
                string error_msg;
                bool val;

                val = this->in_domain_callback(
                    this->ctx,
                    this->info_log.get(),
                    error_msg,
                    src);

                if (error_msg.size()) {
                    throw std::runtime_error(error_msg.c_str());
                }
                return val;
            }

            void set_info_log(std::shared_ptr<Logger> info_log) {
                this->info_log = info_log;
            }

        private:
            string name;
            void* ctx;
            transform_func transform_callback;
            in_domain_func in_domain_callback;
            std::shared_ptr<Logger> info_log;
    };
}
