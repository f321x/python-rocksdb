#pragma once

// DB::Open() / DB::OpenForReadOnly() with one signature across the supported
// RocksDB range.
//
// RocksDB 9.11 introduced overloads that hand the opened DB back through a
// std::unique_ptr<DB>* and deprecated the original DB** ones; RocksDB 11.0
// removed the DB** ones. No single form therefore exists across the supported
// range (8.x only has DB**, 11.x only has std::unique_ptr), so these wrappers
// call whichever one the RocksDB being compiled against provides -- the
// std::unique_ptr form wherever it exists.
//
// Both return the DB as an owning raw pointer, like TransactionDB::Open()
// still does: the Python DB object stores a DB* and closes and deletes it
// explicitly (see DB.close() in _rocksdb.pyx). On failure *dbptr is nullptr.

#include <memory>
#include <string>
#include <vector>

#include "rocksdb/db.h"
#include "rocksdb/version.h"

namespace py_rocks {
#if ROCKSDB_MAJOR > 9 || (ROCKSDB_MAJOR == 9 && ROCKSDB_MINOR >= 11)
    // What DB::Open() writes the opened DB into on this RocksDB.
    using OpenedDB = std::unique_ptr<rocksdb::DB>;

    inline rocksdb::DB* release_opened_db(OpenedDB& db) {
        return db.release();
    }
#else
    using OpenedDB = rocksdb::DB*;

    inline rocksdb::DB* release_opened_db(OpenedDB& db) {
        return db;
    }
#endif

    inline rocksdb::Status OpenDB(
            const rocksdb::DBOptions& db_options,
            const std::string& name,
            const std::vector<rocksdb::ColumnFamilyDescriptor>& column_families,
            std::vector<rocksdb::ColumnFamilyHandle*>* handles,
            rocksdb::DB** dbptr) {
        OpenedDB db{};
        rocksdb::Status status = rocksdb::DB::Open(
            db_options, name, column_families, handles, &db);
        *dbptr = release_opened_db(db);
        return status;
    }

    inline rocksdb::Status OpenDBForReadOnly(
            const rocksdb::DBOptions& db_options,
            const std::string& name,
            const std::vector<rocksdb::ColumnFamilyDescriptor>& column_families,
            std::vector<rocksdb::ColumnFamilyHandle*>* handles,
            rocksdb::DB** dbptr) {
        OpenedDB db{};
        rocksdb::Status status = rocksdb::DB::OpenForReadOnly(
            db_options, name, column_families, handles, &db);
        *dbptr = release_opened_db(db);
        return status;
    }
}
