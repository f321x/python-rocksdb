from libc.stdint cimport uint64_t
from libcpp cimport bool as cpp_bool
from libcpp.string cimport string
from libcpp.vector cimport vector
from .types cimport SequenceNumber

cdef extern from "rocksdb/metadata.h" namespace "rocksdb":
    cdef cppclass SstFileMetaData:
        # With a leading slash, "/000012.sst". DB::CompactFiles() takes it.
        string name
        uint64_t size
        string smallestkey
        string largestkey
        SequenceNumber smallest_seqno
        SequenceNumber largest_seqno
        cpp_bool being_compacted

    cdef cppclass LiveFileMetaData(SstFileMetaData):
        string column_family_name
        int level

    # Its members are const and it has no default constructor: use it in
    # place, through a pointer into ColumnFamilyMetaData.levels.
    cdef cppclass LevelMetaData:
        const int level
        const uint64_t size
        const vector[SstFileMetaData] files

    cdef cppclass ColumnFamilyMetaData:
        uint64_t size
        size_t file_count
        string name
        vector[LevelMetaData] levels
