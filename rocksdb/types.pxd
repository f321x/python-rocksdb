from libc.stdint cimport uint64_t

cdef extern from "rocksdb/types.h" namespace "rocksdb":
    ctypedef uint64_t SequenceNumber

    cdef enum EntryType:
        kEntryPut
        kEntryDelete
        kEntrySingleDelete
        kEntryMerge
        kEntryRangeDeletion
        kEntryBlobIndex
        kEntryOther
