import multiprocessing
import os
import resource
import sys
import shutil
import gc
import threading
import time
import unittest
import rocksdb
from itertools import takewhile
import struct
import tempfile
from rocksdb.merge_operators import UintAddOperator, StringAppendOperator

def int_to_bytes(ob):
    return str(ob).encode('ascii')

class TestHelper(unittest.TestCase):

    def setUp(self):
        self.db_loc = tempfile.mkdtemp()
        self.addCleanup(self._close_db)

    def _close_db(self):
        if hasattr(self, 'db'):
            del self.db
        gc.collect()
        if os.path.exists(self.db_loc):
            shutil.rmtree(self.db_loc)


class TestDB(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options(create_if_missing=True)
        self.db = rocksdb.DB(os.path.join(self.db_loc, "test"), opts)

    def test_options_used_twice(self):
        if sys.version_info[0] == 3:
            assertRaisesRegex = self.assertRaisesRegex
        else:
            assertRaisesRegex = self.assertRaisesRegexp
        expected = "Options object is already used by another DB"
        with assertRaisesRegex(Exception, expected):
            rocksdb.DB(os.path.join(self.db_loc, "test2"), self.db.options)

    def test_unicode_path(self):
        name = os.path.join(self.db_loc, b'M\xc3\xbcnchen'.decode('utf8'))
        rocksdb.DB(name, rocksdb.Options(create_if_missing=True))
        self.addCleanup(shutil.rmtree, name)
        self.assertTrue(os.path.isdir(name))

    def test_get_none(self):
        self.assertIsNone(self.db.get(b'xxx'))

    def test_put_get(self):
        self.db.put(b"a", b"b")
        self.assertEqual(b"b", self.db.get(b"a"))

    def test_multi_get(self):
        self.db.put(b"a", b"1")
        self.db.put(b"b", b"2")
        self.db.put(b"c", b"3")

        ret = self.db.multi_get([b'a', b'b', b'c'])
        ref = {b'a': b'1', b'c': b'3', b'b': b'2'}
        self.assertEqual(ref, ret)

    def test_delete(self):
        self.db.put(b"a", b"b")
        self.assertEqual(b"b", self.db.get(b"a"))
        self.db.delete(b"a")
        self.assertIsNone(self.db.get(b"a"))

    def test_write_batch(self):
        batch = rocksdb.WriteBatch()
        batch.put(b"key", b"v1")
        batch.delete(b"key")
        batch.put(b"key", b"v2")
        batch.put(b"key", b"v3")
        batch.put(b"a", b"b")

        self.db.write(batch)
        ref = {b'a': b'b', b'key': b'v3'}
        ret = self.db.multi_get([b'key', b'a'])
        self.assertEqual(ref, ret)

    def test_write_batch_iter(self):
        batch = rocksdb.WriteBatch()
        self.assertEqual([], list(batch))

        batch.put(b"key1", b"v1")
        batch.put(b"key2", b"v2")
        batch.put(b"key3", b"v3")
        batch.delete(b'a')
        batch.delete(b'key1')
        batch.merge(b'xxx', b'value')

        it = iter(batch)
        del batch
        ref = [
            ('Put', b'key1', b'v1'),
            ('Put', b'key2', b'v2'),
            ('Put', b'key3', b'v3'),
            ('Delete', b'a', b''),
            ('Delete', b'key1', b''),
            ('Merge', b'xxx', b'value')
        ]
        self.assertEqual(ref, list(it))


    def test_key_may_exists(self):
        self.db.put(b"a", b'1')

        self.assertEqual((False, None), self.db.key_may_exist(b"x"))
        self.assertEqual((False, None), self.db.key_may_exist(b'x', True))
        self.assertEqual((True, None), self.db.key_may_exist(b'a'))
        self.assertEqual((True, b'1'), self.db.key_may_exist(b'a', True))

    def test_seek_for_prev(self):
        self.db.put(b'a1', b'a1_value')
        self.db.put(b'a3', b'a3_value')
        self.db.put(b'b1', b'b1_value')
        self.db.put(b'b2', b'b2_value')
        self.db.put(b'c2', b'c2_value')
        self.db.put(b'c4', b'c4_value')

        self.assertEqual(self.db.get(b'a1'), b'a1_value')

        it = self.db.iterkeys()

        it.seek(b'a1')
        self.assertEqual(it.get(), b'a1')
        it.seek(b'a3')
        self.assertEqual(it.get(), b'a3')
        it.seek_for_prev(b'c4')
        self.assertEqual(it.get(), b'c4')
        it.seek_for_prev(b'c3')
        self.assertEqual(it.get(), b'c2')

        it = self.db.itervalues()
        it.seek(b'a1')
        self.assertEqual(it.get(), b'a1_value')
        it.seek(b'a3')
        self.assertEqual(it.get(), b'a3_value')
        it.seek_for_prev(b'c4')
        self.assertEqual(it.get(), b'c4_value')
        it.seek_for_prev(b'c3')
        self.assertEqual(it.get(), b'c2_value')

        it = self.db.iteritems()
        it.seek(b'a1')
        self.assertEqual(it.get(), (b'a1', b'a1_value'))
        it.seek(b'a3')
        self.assertEqual(it.get(), (b'a3', b'a3_value'))
        it.seek_for_prev(b'c4')
        self.assertEqual(it.get(), (b'c4', b'c4_value'))
        it.seek_for_prev(b'c3')
        self.assertEqual(it.get(), (b'c2', b'c2_value'))

        reverse_it = reversed(it)
        it.seek_for_prev(b'c3')
        self.assertEqual(it.get(), (b'c2', b'c2_value'))


    def test_iter_keys(self):
        for x in range(300):
            self.db.put(int_to_bytes(x), int_to_bytes(x))

        it = self.db.iterkeys()

        self.assertEqual([], list(it))

        it.seek_to_last()
        self.assertEqual([b'99'], list(it))

        ref = sorted([int_to_bytes(x) for x in range(300)])
        it.seek_to_first()
        self.assertEqual(ref, list(it))

        it.seek(b'90')
        ref = [
            b'90',
            b'91',
            b'92',
            b'93',
            b'94',
            b'95',
            b'96',
            b'97',
            b'98',
            b'99'
        ]
        self.assertEqual(ref, list(it))

    def test_iter_values(self):
        for x in range(300):
            self.db.put(int_to_bytes(x), int_to_bytes(x * 1000))

        it = self.db.itervalues()

        self.assertEqual([], list(it))

        it.seek_to_last()
        self.assertEqual([b'99000'], list(it))

        ref = sorted([int_to_bytes(x) for x in range(300)])
        ref = [int_to_bytes(int(x) * 1000) for x in ref]
        it.seek_to_first()
        self.assertEqual(ref, list(it))

        it.seek(b'90')
        ref = [int_to_bytes(x * 1000) for x in range(90, 100)]
        self.assertEqual(ref, list(it))

    def test_iter_items(self):
        for x in range(300):
            self.db.put(int_to_bytes(x), int_to_bytes(x * 1000))

        it = self.db.iteritems()

        self.assertEqual([], list(it))

        it.seek_to_last()
        self.assertEqual([(b'99', b'99000')], list(it))

        ref = sorted([int_to_bytes(x) for x in range(300)])
        ref = [(x, int_to_bytes(int(x) * 1000)) for x in ref]
        it.seek_to_first()
        self.assertEqual(ref, list(it))

        it.seek(b'90')
        ref = [(int_to_bytes(x), int_to_bytes(x * 1000)) for x in range(90, 100)]
        self.assertEqual(ref, list(it))

    def test_reverse_iter(self):
        for x in range(100):
            self.db.put(int_to_bytes(x), int_to_bytes(x * 1000))

        it = self.db.iteritems()
        it.seek_to_last()

        ref = reversed(sorted([int_to_bytes(x) for x in range(100)]))
        ref = [(x, int_to_bytes(int(x) * 1000)) for x in ref]

        self.assertEqual(ref, list(reversed(it)))

    def test_snapshot(self):
        self.db.put(b"a", b"1")
        self.db.put(b"b", b"2")

        snapshot = self.db.snapshot()
        self.db.put(b"a", b"2")
        self.db.delete(b"b")

        it = self.db.iteritems()
        it.seek_to_first()
        self.assertEqual({b'a': b'2'}, dict(it))

        it = self.db.iteritems(snapshot=snapshot)
        it.seek_to_first()
        self.assertEqual({b'a': b'1', b'b': b'2'}, dict(it))

    def test_get_property(self):
        for x in range(300):
            x = int_to_bytes(x)
            self.db.put(x, x)

        self.assertIsNotNone(self.db.get_property(b'rocksdb.stats'))
        self.assertIsNotNone(self.db.get_property(b'rocksdb.sstables'))
        self.assertIsNotNone(self.db.get_property(b'rocksdb.num-files-at-level0'))
        self.assertIsNone(self.db.get_property(b'does not exsits'))

    def test_compact_range(self):
        for x in range(10000):
            x = int_to_bytes(x)
            self.db.put(x, x)

        self.db.compact_range()

    def test_write_ignore_missing_column_families(self):
        self.db.put(b"a", b"1", ignore_missing_column_families=True)

    def test_write_no_slowdown(self):
        self.db.put(b"a", b"1", no_slowdown=True)

    def test_write_low_pri(self):
        self.db.put(b"a", b"1", low_pri=True)

    # --- close() lifecycle ------------------------------------------------

    def test_close_reopen(self):
        # Data written before an explicit close() must survive reopening a
        # fresh handle at the same path.
        path = os.path.join(self.db_loc, "test")
        self.db.put(b'persist', b'value')
        self.db.close()

        reopened = rocksdb.DB(path, rocksdb.Options(create_if_missing=False))
        try:
            self.assertEqual(b'value', reopened.get(b'persist'))
        finally:
            reopened.close()
            del reopened
            gc.collect()

    def test_double_close(self):
        # close() is idempotent -- the second call is a guarded no-op and must
        # not raise or crash. (For TransactionDB, run via the inherited suite,
        # this also guards against close() failing to reset the db pointer.)
        self.db.close()
        self.db.close()

    def test_use_after_close_raises(self):
        # Operating on a closed DB must raise cleanly rather than dereferencing
        # a NULL handle and segfaulting.
        self.db.close()
        self.assertRaises(RuntimeError, self.db.put, b'k', b'v')
        self.assertRaises(RuntimeError, self.db.get, b'k')

    # --- flush --------------------------------------------------------------

    def test_flush_writes_the_memtable_into_a_file(self):
        in_memtable = b'rocksdb.num-entries-active-mem-table'
        self.db.put(b'a', b'1')
        self.db.put(b'b', b'2')
        self.assertEqual(b'2', self.db.get_property(in_memtable))
        self.assertEqual([], self.db.get_live_files_metadata())

        self.db.flush()

        self.assertEqual(b'0', self.db.get_property(in_memtable))
        (table_file,) = self.db.get_live_files_metadata()
        self.assertEqual(0, table_file['level'])
        self.assertEqual(
            (b'a', b'b'), (table_file['smallestkey'], table_file['largestkey']))
        self.assertEqual(b'1', self.db.get(b'a'))

    def test_flush_with_nothing_to_write(self):
        self.db.flush()
        self.assertEqual([], self.db.get_live_files_metadata())

    def test_flush_closed_db(self):
        self.db.close()
        with self.assertRaisesRegex(RuntimeError, 'closed DB'):
            self.db.flush()

    # --- live files / column-family metadata ------------------------------

    def test_live_files_metadata(self):
        for x in range(10000):
            x = int_to_bytes(x)
            self.db.put(x, x)
        self.db.flush()

        meta = self.db.get_live_files_metadata()
        self.assertIsInstance(meta, list)
        self.assertGreaterEqual(len(meta), 1)

        entry = meta[0]
        self.assertEqual(
            {'name', 'column_family_name', 'level', 'size', 'smallestkey',
             'largestkey', 'smallest_seqno', 'largest_seqno',
             'being_compacted'},
            set(entry.keys()))
        self.assertIsInstance(entry['name'], str)
        self.assertEqual(b'default', entry['column_family_name'])
        self.assertIs(False, entry['being_compacted'])
        self.assertIsInstance(entry['level'], int)
        self.assertIsInstance(entry['size'], int)
        self.assertGreater(entry['size'], 0)
        self.assertIsInstance(entry['smallestkey'], bytes)
        self.assertIsInstance(entry['largestkey'], bytes)
        self.assertIsInstance(entry['smallest_seqno'], int)
        self.assertIsInstance(entry['largest_seqno'], int)

    def test_column_family_meta_data(self):
        for x in range(10000):
            x = int_to_bytes(x)
            self.db.put(x, x)
        self.db.compact_range()

        meta = self.db.get_column_family_meta_data()
        self.assertEqual(
            {'name', 'size', 'file_count', 'levels'}, set(meta.keys()))
        self.assertEqual(b'default', meta['name'])
        self.assertIsInstance(meta['size'], int)
        self.assertGreater(meta['size'], 0)
        self.assertIsInstance(meta['file_count'], int)
        self.assertGreaterEqual(meta['file_count'], 1)

    def test_column_family_meta_data_lists_the_files_of_every_level(self):
        for x in range(10000):
            x = int_to_bytes(x)
            self.db.put(x, x)
        self.db.compact_range()

        meta = self.db.get_column_family_meta_data()
        levels = meta['levels']
        self.assertEqual(
            list(range(self.db.options.num_levels)),
            [level['level'] for level in levels])
        for level in levels:
            self.assertEqual({'level', 'size', 'files'}, set(level.keys()))
            self.assertEqual(
                level['size'], sum(f['size'] for f in level['files']))
        self.assertEqual(meta['size'], sum(level['size'] for level in levels))
        self.assertEqual(
            meta['file_count'], sum(len(level['files']) for level in levels))

        # The same files, described the same way, as in the list of all files.
        listed = [dict(f, level=level['level'], column_family_name=meta['name'])
                  for level in levels for f in level['files']]
        self.assertEqual(self.db.get_live_files_metadata(), listed)

    # --- negative / error paths -------------------------------------------

    def test_open_missing_db(self):
        missing = os.path.join(self.db_loc, "does_not_exist")
        # The concrete subclass (NotFound / RocksIOError) is RocksDB-version
        # dependent, so assert against the common base.
        self.assertRaises(
            rocksdb.Error,
            rocksdb.DB, missing, rocksdb.Options(create_if_missing=False))

    def test_open_error_if_exists(self):
        # Create-and-close a throwaway DB at a fresh path (so this is the
        # error_if_exists check, not a file-lock error from self.db), then
        # reopening it with error_if_exists=True must fail.
        path = os.path.join(self.db_loc, "exists_test")
        tmp = rocksdb.DB(path, rocksdb.Options(create_if_missing=True))
        tmp.close()
        del tmp
        gc.collect()

        self.assertRaises(
            rocksdb.Error,
            rocksdb.DB, path,
            rocksdb.Options(create_if_missing=True, error_if_exists=True))

    def test_put_non_bytes_key(self):
        self.assertRaises(TypeError, self.db.put, u'not-bytes', b'v')
        self.assertRaises(TypeError, self.db.put, 123, b'v')

    def test_put_non_bytes_value(self):
        self.assertRaises(TypeError, self.db.put, b'k', u'not-bytes')
        self.assertRaises(TypeError, self.db.put, b'k', 123)

    # --- read-only mode ----------------------------------------------------

    def test_read_only_open(self):
        path = os.path.join(self.db_loc, "test")
        self.db.put(b'k', b'v')
        self.db.close()

        ro = rocksdb.DB(
            path, rocksdb.Options(create_if_missing=False), read_only=True)
        try:
            self.assertEqual(b'v', ro.get(b'k'))
            self.assertRaises(rocksdb.NotSupported, ro.put, b'k2', b'v2')
        finally:
            ro.close()
            del ro
            gc.collect()

    # --- multi_get edge cases ---------------------------------------------

    def test_multi_get_missing_key(self):
        self.db.put(b'present', b'v')
        ret = self.db.multi_get([b'present', b'absent'])
        self.assertEqual({b'present': b'v', b'absent': None}, ret)

    def test_multi_get_as_list(self):
        self.db.put(b'a', b'va')
        self.db.put(b'b', b'vb')
        # as_dict=False returns a parallel list -- duplicates preserved, missing
        # keys mapped to None -- unlike the dict form which de-dups keys.
        ret = self.db.multi_get([b'a', b'b', b'a', b'missing'], as_dict=False)
        self.assertEqual([b'va', b'vb', b'va', None], ret)


class AssocCounter(rocksdb.interfaces.AssociativeMergeOperator):
    def merge(self, key, existing_value, value):
        if existing_value:
            return (True, int_to_bytes(int(existing_value) + int(value)))
        return (True, value)

    def name(self):
        return b'AssocCounter'


class TestUint64Merge(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options()
        opts.create_if_missing = True
        opts.merge_operator = UintAddOperator()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def test_merge(self):
        self.db.put(b'a', struct.pack('Q', 5566))
        for x in range(1000):
            self.db.merge(b"a", struct.pack('Q', x))
        self.assertEqual(5566 + sum(range(1000)), struct.unpack('Q', self.db.get(b'a'))[0])


#  class TestPutMerge(TestHelper):
    #  def setUp(self):
        #  TestHelper.setUp(self)
        #  opts = rocksdb.Options()
        #  opts.create_if_missing = True
        #  opts.merge_operator = "put"
        #  self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    #  def test_merge(self):
        #  self.db.put(b'a', b'ccc')
        #  self.db.merge(b'a', b'ddd')
        #  self.assertEqual(self.db.get(b'a'), 'ddd')

#  class TestPutV1Merge(TestHelper):
    #  def setUp(self):
        #  TestHelper.setUp(self)
        #  opts = rocksdb.Options()
        #  opts.create_if_missing = True
        #  opts.merge_operator = "put_v1"
        #  self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    #  def test_merge(self):
        #  self.db.put(b'a', b'ccc')
        #  self.db.merge(b'a', b'ddd')
        #  self.assertEqual(self.db.get(b'a'), 'ddd')

class TestStringAppendOperatorMerge(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options()
        opts.create_if_missing = True
        opts.merge_operator = StringAppendOperator()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    # NOTE(sileht): Raise "Corruption: Error: Could not perform merge." on PY3
    #@unittest.skipIf(sys.version_info[0] == 3,
    #                 "Unexpected behavior on PY3")
    def test_merge(self):
        self.db.put(b'a', b'ccc')
        self.db.merge(b'a', b'ddd')
        self.assertEqual(self.db.get(b'a'), b'ccc,ddd')

#  class TestStringMaxOperatorMerge(TestHelper):
    #  def setUp(self):
        #  TestHelper.setUp(self)
        #  opts = rocksdb.Options()
        #  opts.create_if_missing = True
        #  opts.merge_operator = "max"
        #  self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    #  def test_merge(self):
        #  self.db.put(b'a', int_to_bytes(55))
        #  self.db.merge(b'a', int_to_bytes(56))
        #  self.assertEqual(int(self.db.get(b'a')), 56)


class TestAssocMerge(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options()
        opts.create_if_missing = True
        opts.merge_operator = AssocCounter()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def test_merge(self):
        for x in range(1000):
            self.db.merge(b"a", int_to_bytes(x))
        self.assertEqual(sum(range(1000)), int(self.db.get(b'a')))


class FullCounter(rocksdb.interfaces.MergeOperator):
    def name(self):
        return b'fullcounter'

    def full_merge(self, key, existing_value, operand_list):
        ret = sum([int(x) for x in operand_list])
        if existing_value:
            ret += int(existing_value)

        return (True, int_to_bytes(ret))

    def partial_merge(self, key, left, right):
        return (True, int_to_bytes(int(left) + int(right)))


class TestFullMerge(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options()
        opts.create_if_missing = True
        opts.merge_operator = FullCounter()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def test_merge(self):
        for x in range(1000):
            self.db.merge(b"a", int_to_bytes(x))
        self.assertEqual(sum(range(1000)), int(self.db.get(b'a')))


class SimpleComparator(rocksdb.interfaces.Comparator):
    def name(self):
        return b'mycompare'

    def compare(self, a, b):
        a = int(a)
        b = int(b)
        if a < b:
            return -1
        if a == b:
            return 0
        if a > b:
            return 1


class TestComparator(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options()
        opts.create_if_missing = True
        opts.comparator = SimpleComparator()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def test_compare(self):
        for x in range(1000):
            self.db.put(int_to_bytes(x), int_to_bytes(x))

        self.assertEqual(b'300', self.db.get(b'300'))


class RaisingComparator(rocksdb.interfaces.Comparator):
    def name(self):
        return b'raising'

    def compare(self, a, b):
        raise ValueError('boom in compare')


class TestRaisingCallback(TestHelper):
    # Regression guard for the Cython 3 `noexcept` migration: a Python
    # exception raised inside a C/C++ callback must surface as a Python-level
    # exception (with its message intact) instead of unwinding into C++ and
    # aborting the process.
    def test_raising_comparator_surfaces_python_exception(self):
        opts = rocksdb.Options(create_if_missing=True)
        opts.comparator = RaisingComparator()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)
        with self.assertRaises(Exception) as ctx:
            # Inserting keys forces key comparisons, which raise in Python.
            # If the process survives to raise here, noexcept worked.
            for x in range(100):
                self.db.put(int_to_bytes(x), b'v')
        self.assertIn('boom in compare', str(ctx.exception))


class TestBackup(TestHelper):
    # Validates the BackupEngine bindings against modern RocksDB
    # (rocksdb/utilities/backup_engine.h, BackupEngineOptions, IOStatus).
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options(create_if_missing=True)
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def test_backup_and_restore(self):
        self.db.put(b'key', b'value')

        backup_dir = os.path.join(self.db_loc, 'backup')
        engine = rocksdb.BackupEngine(backup_dir)
        engine.create_backup(self.db, flush_before_backup=True)

        info = engine.get_backup_info()
        self.assertEqual(1, len(info))
        self.assertEqual(1, info[0]['backup_id'])

        # Close the original DB, then restore the backup into a fresh location.
        del self.db
        gc.collect()
        restore_dir = os.path.join(self.db_loc, 'restored')
        engine.restore_latest_backup(restore_dir, restore_dir)

        self.db = rocksdb.DB(restore_dir, rocksdb.Options(create_if_missing=False))
        self.assertEqual(b'value', self.db.get(b'key'))


class StaticPrefix(rocksdb.interfaces.SliceTransform):
    def name(self):
        return b'static'

    def transform(self, src):
        return (0, 5)

    def in_domain(self, src):
        return len(src) >= 5

class TestPrefixExtractor(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options(create_if_missing=True)
        opts.prefix_extractor = StaticPrefix()
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def _fill_db(self):
        for x in range(3000):
            keyx = hex(x)[2:].zfill(5).encode('utf8') + b'.x'
            keyy = hex(x)[2:].zfill(5).encode('utf8') + b'.y'
            keyz = hex(x)[2:].zfill(5).encode('utf8') + b'.z'
            self.db.put(keyx, b'x')
            self.db.put(keyy, b'y')
            self.db.put(keyz, b'z')


    def test_prefix_iterkeys(self):
        self._fill_db()
        self.assertEqual(b'x', self.db.get(b'00001.x'))
        self.assertEqual(b'y', self.db.get(b'00001.y'))
        self.assertEqual(b'z', self.db.get(b'00001.z'))

        it = self.db.iterkeys()
        it.seek(b'00002')

        ref = [b'00002.x', b'00002.y', b'00002.z']
        ret = takewhile(lambda key: key.startswith(b'00002'), it)
        self.assertEqual(ref, list(ret))

    def test_prefix_iteritems(self):
        self._fill_db()

        it = self.db.iteritems()
        it.seek(b'00002')

        ref = {b'00002.z': b'z', b'00002.y': b'y', b'00002.x': b'x'}
        ret = takewhile(lambda item: item[0].startswith(b'00002'), it)
        self.assertEqual(ref, dict(ret))

class TestFixedPrefixExtractor(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options(create_if_missing=True, prefix_extractor=4)
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), opts)

    def _fill_db(self):
        for x in range(3000):
            keyx = b'%05x.%b' % (x, b'x')
            keyy = b'%05x.%b' % (x, b'y')
            keyz = b'%05x.%b' % (x, b'z')
            self.db.put(keyx, b'x')
            self.db.put(keyy, b'y')
            self.db.put(keyz, b'z')

    def test_prefix_iterkeys(self):
        self._fill_db()
        self.assertEqual(b'x', self.db.get(b'00001.x'))
        self.assertEqual(b'y', self.db.get(b'00001.y'))
        self.assertEqual(b'z', self.db.get(b'00001.z'))

        it = self.db.iterkeys()
        it.seek(b'00002')

        ref = [b'00002.x', b'00002.y', b'00002.z']
        ret = takewhile(lambda key: key.startswith(b'00002'), it)
        self.assertEqual(ref, list(ret))

    def test_prefix_iteritems(self):
        self._fill_db()

        it = self.db.iteritems()
        it.seek(b'00002')

        ref = {b'00002.z': b'z', b'00002.y': b'y', b'00002.x': b'x'}
        ret = takewhile(lambda item: item[0].startswith(b'00002'), it)
        self.assertEqual(ref, dict(ret))


class ChildProcessTest(TestHelper):
    """For scenarios that need a process of their own: each one is a function
    that runs in a child process, which is killed when it takes too long."""

    TIMEOUT = 60  # seconds; the scenarios take a few at most

    def assert_completes(self, scenario, *args):
        child = multiprocessing.get_context('spawn').Process(
            target=scenario, args=args)
        child.start()
        child.join(self.TIMEOUT)
        if child.is_alive():
            child.kill()
            child.join()
            self.fail('%s%r did not finish within %d seconds'
                      % (scenario.__name__, args, self.TIMEOUT))
        self.assertEqual(0, child.exitcode)


class HangingScenarioTest(ChildProcessTest):
    """For scenarios that fail by hanging.

    RocksDB calls the Python callbacks from its own threads, some of them while
    it holds its DB mutex or while a Python thread waits for it. If that Python
    thread waited with the GIL held, the callback could never run and neither
    thread would ever continue. The stuck thread would keep the GIL, so the
    hang cannot be noticed from inside the process.
    """


def open_and_close_many_times(db_path, transactional):
    """Closing a DB gives back its memory. RocksDB keeps the DB object, some
    100 kB with what it holds, until that object is deleted as well."""
    def open_db():
        opts = rocksdb.Options(create_if_missing=True)
        if transactional:
            return rocksdb.TransactionDB(
                db_path, opts, tdb_opts=rocksdb.TransactionDBOptions())
        return rocksdb.DB(db_path, opts)

    def open_and_close(times):
        for _ in range(times):
            open_db().close()

    def peak_memory():
        # Reported in kilobytes, on macOS in bytes.
        unit = 1 if sys.platform == 'darwin' else 1024
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit

    open_and_close(100)  # also allocates what is allocated only once
    before = peak_memory()
    open_and_close(400)
    grown = peak_memory() - before
    assert grown < 400 * 50_000, '%d bytes per DB' % (grown / 400)


class TestMemoryOfClosedDB(ChildProcessTest):
    # In a child process: memory that earlier tests have used and freed would
    # hide the growth.
    def test_db(self):
        self.assert_completes(
            open_and_close_many_times, os.path.join(self.db_loc, 'test'), False)

    def test_transaction_db(self):
        self.assert_completes(
            open_and_close_many_times, os.path.join(self.db_loc, 'test'), True)


def pass_none_for_objects(db_loc):
    """None is not an Options, a WriteBatch or a DB: whatever needs one of the
    binding's objects has to refuse it."""
    db_path = os.path.join(db_loc, 'db')
    other_path = os.path.join(db_loc, 'other')
    db = rocksdb.DB(db_path, rocksdb.Options(create_if_missing=True))
    engine = rocksdb.BackupEngine(os.path.join(db_loc, 'backups'))
    opts = rocksdb.Options()
    cf_opts = rocksdb.ColumnFamilyOptions()

    calls = {
        'DB': lambda: rocksdb.DB(other_path, None),
        'TransactionDB': lambda: rocksdb.TransactionDB(other_path, None),
        'repair_db': lambda: rocksdb.repair_db(other_path, None),
        'list_column_families':
            lambda: rocksdb.list_column_families(db_path, None),
        'write': lambda: db.write(None),
        'create_column_family':
            lambda: db.create_column_family(b'more', None),
        'drop_column_family': lambda: db.drop_column_family(None),
        'create_backup': lambda: engine.create_backup(None),
        'Options.table_factory':
            lambda: setattr(opts, 'table_factory', None),
        'Options.memtable_factory':
            lambda: setattr(opts, 'memtable_factory', None),
        'ColumnFamilyOptions.table_factory':
            lambda: setattr(cf_opts, 'table_factory', None),
        'ColumnFamilyOptions.memtable_factory':
            lambda: setattr(cf_opts, 'memtable_factory', None),
    }
    for name, call in calls.items():
        try:
            call()
        except TypeError:
            continue
        raise AssertionError('%s accepted None' % name)
    db.close()


def open_transaction_db_without_its_options(db_path):
    db = rocksdb.TransactionDB(db_path, rocksdb.Options(create_if_missing=True))
    db.put(b'a', b'b')
    assert db.get(b'a') == b'b'
    assert isinstance(db.transaction_options, rocksdb.TransactionDBOptions)
    db.close()


class TestMissingObjects(ChildProcessTest):
    # In a child process: these crashed the interpreter.
    def test_none_is_refused(self):
        self.assert_completes(pass_none_for_objects, self.db_loc)

    def test_transaction_db_options_are_optional(self):
        self.assert_completes(
            open_transaction_db_without_its_options,
            os.path.join(self.db_loc, 'test'))


def get_from_iterators_without_an_entry(db_path):
    """get() returns the entry an iterator points at, and None where it points
    at none: before the first seek, past either end and in an empty DB."""
    db = rocksdb.DB(db_path, rocksdb.Options(create_if_missing=True))

    def iterators():
        return db.iterkeys(), db.itervalues(), db.iteritems()

    for it in iterators():
        assert it.get() is None  # not positioned yet
        it.seek_to_first()
        assert it.get() is None  # nothing to position at
        assert reversed(it).get() is None

    db.put(b'a', b'1')
    db.put(b'b', b'2')
    firsts = b'a', b'1', (b'a', b'1')
    lasts = b'b', b'2', (b'b', b'2')
    for it, first, last in zip(iterators(), firsts, lasts):
        assert it.get() is None  # not positioned yet
        assert reversed(it).get() is None
        it.seek_to_first()
        assert it.get() == first
        it.seek(b'c')
        assert it.get() is None  # past the last key
        it.seek_to_last()
        assert it.get() == last
        assert reversed(it).get() == last
        list(it)
        assert it.get() is None  # ran off the end
        it.seek_to_first()
        list(reversed(it))
        assert it.get() is None  # ran off the beginning
    db.close()


class TestIteratorWithoutAnEntry(ChildProcessTest):
    # In a child process: with some builds of RocksDB this aborted the
    # interpreter.
    def test_get_returns_none(self):
        self.assert_completes(
            get_from_iterators_without_an_entry,
            os.path.join(self.db_loc, 'test'))


# What RocksDB calls back into Python for while it flushes and compacts:
# label -> (Options attribute, callback class).
BACKGROUND_CALLBACKS = {
    'comparator': ('comparator', SimpleComparator),
    'merge operator': ('merge_operator', FullCounter),
    'associative merge operator': ('merge_operator', AssocCounter),
    'prefix extractor': ('prefix_extractor', StaticPrefix),
}


def write_out_with_callback(label, method, db_path):
    """Fill a DB that uses the given callback, have RocksDB's threads write it
    out with flush() or compact_range(), read it back."""
    option, callback_class = BACKGROUND_CALLBACKS[label]
    opts = rocksdb.Options(create_if_missing=True)
    setattr(opts, option, callback_class())
    if option == 'prefix_extractor':
        # Only with a filter policy is the extractor needed to write SST files.
        opts.table_factory = rocksdb.BlockBasedTableFactory(
            filter_policy=rocksdb.BloomFilterPolicy(10))
    db = rocksdb.DB(db_path, opts)

    keys = [int_to_bytes(x) for x in range(10000, 10100)]
    for key in keys:
        if option == 'merge_operator':
            db.merge(key, b'1')
            db.merge(key, b'2')
        else:
            db.put(key, b'3')

    getattr(db, method)()

    assert [db.get(key) for key in keys] == [b'3'] * len(keys)
    db.close()


class TestWaitingForBackgroundCallbacks(HangingScenarioTest):
    """flush() and compact_range() return only once RocksDB's background
    threads have flushed and compacted, which they cannot do without calling
    the callbacks.
    """

    def assert_returns(self, method):
        for label in BACKGROUND_CALLBACKS:
            with self.subTest(label):
                db_path = os.path.join(self.db_loc, label.replace(' ', '_'))
                self.assert_completes(
                    write_out_with_callback, label, method, db_path)

    def test_flush_returns(self):
        self.assert_returns('flush')

    def test_compact_range_returns(self):
        self.assert_returns('compact_range')


class SlowOnRocksdbThreads(rocksdb.interfaces.Comparator):
    """Bytewise order, but slow the first few times RocksDB calls it from one
    of its own threads. With a compaction due when the DB is opened, that is
    while RocksDB picks the compaction, which it does with its DB mutex held.
    """

    def __init__(self):
        self.python_thread = threading.get_ident()
        self.slow_calls = 10

    def compare(self, a, b):
        if self.slow_calls and threading.get_ident() != self.python_thread:
            self.slow_calls -= 1
            time.sleep(0.002)
        return (a > b) - (a < b)

    def name(self):
        return b'SlowOnRocksdbThreads'


def reopen_while_compacting(db_path, with_iterator):
    """Close and reopen a DB over and over while RocksDB compacts it.

    Every reopen flushes the recovered writes into a level-0 file, and here one
    such file is enough to start a compaction. So the DB is opened, an iterator
    destroyed and the DB closed again while RocksDB is picking a compaction:
    all three need the DB mutex that it holds while it calls the comparator.
    """
    def open_db():
        return rocksdb.DB(db_path, rocksdb.Options(
            create_if_missing=True,
            comparator=SlowOnRocksdbThreads(),
            level0_file_num_compaction_trigger=1))

    rounds = 10
    db = open_db()
    for round_ in range(rounds):
        it = db.iterkeys() if with_iterator else None
        for x in range(100, 110):
            db.put(int_to_bytes(x), int_to_bytes(round_))
        del it
        db.close()
        db = open_db()

    assert db.get(b'105') == int_to_bytes(rounds - 1)
    db.close()


class TestComparatorCalledWithDbMutexHeld(HangingScenarioTest):
    def test_close_and_reopen(self):
        self.assert_completes(
            reopen_while_compacting, os.path.join(self.db_loc, 'test'), False)

    def test_destroy_iterator(self):
        self.assert_completes(
            reopen_while_compacting, os.path.join(self.db_loc, 'test'), True)


def lose_in_cycle(*objects):
    """Put the objects into a reference cycle. Once the caller has dropped its
    own references, only the cycle collector can free them."""
    cycle = list(objects)
    cycle.append(cycle)


class TestGarbageCollection(TestHelper):
    """Nobody has to close a DB or release its iterators and snapshots: that
    happens when they are garbage collected. It has to work as well when a
    reference cycle leaves them to the cycle collector, which clears the
    objects of a cycle before it deallocates them.
    """

    def setUp(self):
        TestHelper.setUp(self)
        self.path = os.path.join(self.db_loc, 'test')

    def open_db(self):
        return rocksdb.DB(self.path, rocksdb.Options(create_if_missing=True))

    def assert_closed(self):
        # RocksDB refuses to open a path that an open DB still has locked.
        db = self.open_db()
        self.assertEqual(b'1', db.get(b'a'))
        db.close()

    def test_db(self):
        db = self.open_db()
        db.put(b'a', b'1')
        lose_in_cycle(db)
        del db
        gc.collect()
        self.assert_closed()

    def test_db_with_iterator_and_snapshot(self):
        db = self.open_db()
        db.put(b'a', b'1')
        lose_in_cycle(db, db.iterkeys(), db.snapshot())
        del db
        gc.collect()
        self.assert_closed()

    def test_iterator_holding_the_last_reference_to_its_db(self):
        db = self.open_db()
        db.put(b'a', b'1')
        it = db.iteritems()
        it.seek_to_first()
        lose_in_cycle(it)
        del db, it
        gc.collect()
        self.assert_closed()

    def test_snapshot_holding_the_last_reference_to_its_db(self):
        db = self.open_db()
        db.put(b'a', b'1')
        lose_in_cycle(db.snapshot())
        del db
        gc.collect()
        self.assert_closed()


class ActsInsideCall(rocksdb.interfaces.Comparator):
    """Bytewise order. One of its calls runs `action` first: the next call on
    the thread that created the comparator, or the next one from another
    thread, which is where RocksDB's own threads call it. The latter waits for
    `proceed` before it acts.
    """

    WAIT = 30  # seconds

    def __init__(self, action):
        self.action = action
        self.python_thread = threading.get_ident()
        self.act_on_other_thread = None  # not asked to act
        self.entered = threading.Event()
        self.proceed = threading.Event()
        self.acted = threading.Event()

    def act_in_next_call(self, on_other_thread):
        self.act_on_other_thread = on_other_thread

    def compare(self, a, b):
        on_other_thread = threading.get_ident() != self.python_thread
        if self.act_on_other_thread is on_other_thread:
            self.act_on_other_thread = None
            self.entered.set()
            if on_other_thread:
                self.proceed.wait(self.WAIT)
            self.action()
            self.acted.set()
        return (a > b) - (a < b)

    def name(self):
        return b'ActsInsideCall'


class TestFlushWithoutWaiting(TestHelper):
    def test_returns_before_the_file_is_written(self):
        comparator = ActsInsideCall(lambda: None)
        self.db = rocksdb.DB(os.path.join(self.db_loc, 'test'), rocksdb.Options(
            create_if_missing=True, comparator=comparator))
        for x in range(10):
            self.db.put(int_to_bytes(x), b'v')

        # The RocksDB thread that flushes stays inside the comparator until
        # it is told to proceed, which is after flush() has returned.
        comparator.act_in_next_call(on_other_thread=True)
        self.db.flush(wait=False)
        self.assertTrue(comparator.entered.wait(comparator.WAIT))
        self.assertFalse(comparator.acted.is_set())
        comparator.proceed.set()

        deadline = time.monotonic() + comparator.WAIT
        while (not self.db.get_live_files_metadata()
               and time.monotonic() < deadline):
            time.sleep(0.01)
        self.assertEqual(1, len(self.db.get_live_files_metadata()))


def open_with_two_files_to_compact(db_path, comparator):
    """Open a DB with two files in level 0. compact_range() then picks the
    files to compact on the calling thread, with the DB mutex held, and has to
    compare their keys for that."""
    def open_db():
        return rocksdb.DB(db_path, rocksdb.Options(
            create_if_missing=True, comparator=comparator))

    db = open_db()
    for round_ in range(2):
        for x in range(100, 110):
            db.put(int_to_bytes(x), int_to_bytes(round_))
        db.close()
        db = open_db()
    return db


def collect_while_picking_compaction(db_path, kind):
    """Have the cycle collector free a snapshot or an iterator of a DB inside
    a comparator call that RocksDB makes with the mutex of that DB held."""
    comparator = ActsInsideCall(gc.collect)
    db = open_with_two_files_to_compact(db_path, comparator)
    # Something to flush before compacting. The flush replaces the version an
    # iterator reads from, and up to RocksDB 11.0 destroying an iterator takes
    # the DB mutex only if its version is no longer current.
    db.put(b'105', b'2')

    # What RocksDB reports to be holding while there is such an object.
    if kind == 'snapshot':
        create, held, nothing = db.snapshot, b'rocksdb.num-snapshots', b'0'
    else:
        # An iterator keeps the version it reads from alive.
        create, held, nothing = db.iterkeys, b'rocksdb.num-live-versions', b'1'

    gc.disable()
    lose_in_cycle(create())
    comparator.act_in_next_call(on_other_thread=False)
    db.compact_range()
    assert comparator.acted.is_set()

    # Its finalizer was postponed. Creating the next one runs it.
    create()
    assert db.get_property(held) == nothing

    assert db.get(b'105') == b'2'
    db.close()


def abandon_db_while_flushing(db_path, comparator):
    """Leave an open DB to the cycle collector, and have its comparator act
    inside a call on the RocksDB thread that flushes this DB's memtable."""
    db = rocksdb.DB(db_path, rocksdb.Options(
        create_if_missing=True,
        comparator=comparator,
        write_buffer_size=64 * 1024))

    gc.disable()
    comparator.act_in_next_call(on_other_thread=True)
    for x in range(100):  # more than the memtable holds: RocksDB flushes it
        db.put(int_to_bytes(1000 + x), b'v' * 1024)
    assert comparator.entered.wait(comparator.WAIT)
    lose_in_cycle(db)
    del db
    comparator.proceed.set()


def collect_db_while_flushing(db_path):
    """Have the cycle collector free an open DB on the RocksDB thread that
    does this DB's background work."""
    comparator = ActsInsideCall(gc.collect)
    abandon_db_while_flushing(db_path, comparator)
    assert comparator.acted.wait(comparator.WAIT)

    # Its finalizer was postponed. Opening the next DB runs it, and so closes
    # the first one: RocksDB refuses to open a path that an open DB has locked.
    db = rocksdb.DB(db_path, rocksdb.Options(
        comparator=ActsInsideCall(gc.collect)))
    assert db.get(b'1000') == b'v' * 1024
    db.close()


def collect_db_while_flushing_and_exit(db_path):
    """Like collect_db_while_flushing(), but nothing runs the postponed
    finalizer before the interpreter exits, and that happens while RocksDB is
    still inside the comparator call.

    From Python 3.14 on, a thread that needs the interpreter after it has
    begun to exit is stopped for good, and RocksDB waits for its threads when
    the process exits: a DB that is still open then keeps it from exiting.
    """
    collected = threading.Event()

    def collect_and_linger():
        gc.collect()
        collected.set()
        time.sleep(1)  # the interpreter begins to exit meanwhile

    abandon_db_while_flushing(db_path, ActsInsideCall(collect_and_linger))
    assert collected.wait(ActsInsideCall.WAIT)


def deallocate_finalized_snapshot_in_callback(db_path):
    """Drop the last reference to a snapshot inside a comparator call that
    RocksDB makes with the DB mutex held, while another thread holds the
    lifecycle lock of the DB and waits for that mutex. The finalizer of the
    snapshot has run before, so this deallocates it on the spot.

    A free-threaded interpreter gets there by itself: the collector runs
    inside the call and postpones the finalizer, another thread runs it and
    drops the last reference, and the object returns to the thread that owns
    that reference to be deallocated. Here an object that resurrects the
    snapshot sets the same thing up on every build.
    """
    kept = []

    class Resurrects:
        def __init__(self, obj):
            self.obj = obj
            self.me = self  # leaves it to the cycle collector

        def __del__(self):
            kept.append(self.obj)

    def drop_snapshot():
        time.sleep(1)  # by now the other thread waits for the DB mutex
        kept.clear()

    comparator = ActsInsideCall(drop_snapshot)
    db = open_with_two_files_to_compact(db_path, comparator)
    Resurrects(db.snapshot())
    gc.collect()
    assert len(kept) == 1  # finalized, and still alive

    def create_column_family():
        assert comparator.entered.wait(comparator.WAIT)
        # Takes the lifecycle lock, then waits for the DB mutex.
        db.create_column_family(b'more', rocksdb.ColumnFamilyOptions())

    other_thread = threading.Thread(target=create_column_family)
    other_thread.start()
    comparator.act_in_next_call(on_other_thread=False)
    db.compact_range()
    other_thread.join()

    assert not kept
    assert len(db.column_families) == 2
    db.close()


class TestGarbageCollectionInsideCallback(HangingScenarioTest):
    """The cycle collector can run anywhere, also inside a callback that
    RocksDB makes while it holds its DB mutex or on the thread that does the
    background work. What it frees there cannot be given back to RocksDB on
    the spot: that needs the same mutex, or waits for that very thread.
    """

    def test_snapshot(self):
        self.assert_completes(
            collect_while_picking_compaction,
            os.path.join(self.db_loc, 'test'), 'snapshot')

    def test_iterator(self):
        self.assert_completes(
            collect_while_picking_compaction,
            os.path.join(self.db_loc, 'test'), 'iterator')

    def test_db(self):
        self.assert_completes(
            collect_db_while_flushing, os.path.join(self.db_loc, 'test'))

    def test_db_before_interpreter_exit(self):
        self.assert_completes(
            collect_db_while_flushing_and_exit,
            os.path.join(self.db_loc, 'test'))

    def test_deallocation_after_the_finalizer(self):
        self.assert_completes(
            deallocate_finalized_snapshot_in_callback,
            os.path.join(self.db_loc, 'test'))


def exit_with_db_open(db_path):
    """Let the interpreter exit with a DB that is still open and referenced,
    while RocksDB is inside a call of its comparator on the thread that
    flushes the memtable.

    A thread that needs the interpreter after it has begun to exit never
    continues: it is blocked for good, up to Python 3.13 ended. RocksDB waits
    for its threads when the process exits, and the DB, which is finalized
    during the exit, waits for the flush.
    """
    global db_left_open
    comparator = ActsInsideCall(lambda: time.sleep(1))
    db_left_open = rocksdb.DB(db_path, rocksdb.Options(
        create_if_missing=True,
        comparator=comparator,
        write_buffer_size=64 * 1024))
    comparator.act_in_next_call(on_other_thread=True)
    comparator.proceed.set()
    for x in range(100):  # more than the memtable holds: RocksDB flushes it
        db_left_open.put(int_to_bytes(1000 + x), b'v' * 1024)
    assert comparator.entered.wait(comparator.WAIT)


class TestInterpreterExit(HangingScenarioTest):
    def test_db_left_open(self):
        self.assert_completes(
            exit_with_db_open, os.path.join(self.db_loc, 'test'))


class NotifyingCounter(AssocCounter):
    """Calls `inside_merge`, if there is one, whenever RocksDB has it merge."""

    inside_merge = None

    def merge(self, key, existing_value, value):
        if self.inside_merge is not None:
            self.inside_merge()
        return AssocCounter.merge(self, key, existing_value, value)


class TestCompactFiles(TestHelper):
    """compact_files() merges the table files it is given."""

    db_class = rocksdb.DB

    def setUp(self):
        TestHelper.setUp(self)
        self.options = {}
        self.db = self.open_db()

    def open_db(self):
        # RocksDB compacts nothing here by itself.
        opts = rocksdb.Options(
            create_if_missing=True,
            create_missing_column_families=True,
            disable_auto_compactions=True,
            **self.options)
        other = rocksdb.ColumnFamilyOptions(disable_auto_compactions=True)
        return self.db_class(
            os.path.join(self.db_loc, 'test'), opts,
            column_families={b'other': other})

    def reopen(self, **options):
        self.options = options
        self.db.close()
        self.db = self.open_db()

    def files(self, column_family=b'default'):
        return [f for f in self.db.get_live_files_metadata()
                if f['column_family_name'] == column_family]

    def flush(self, column_family=b'default'):
        """Returns the table file that now holds what was written to the
        column family."""
        before = [f['name'] for f in self.files(column_family)]
        self.db.flush(self.db.get_column_family(column_family))
        (new,) = [f for f in self.files(column_family)
                  if f['name'] not in before]
        self.assertEqual(0, new['level'])
        return new

    def test_merges_the_named_files_and_no_others(self):
        for x in range(100):
            self.db.put(int_to_bytes(x), b'old')
        self.flush()
        self.db.compact_range()
        (large,) = self.files()
        self.assertGreater(large['level'], 0)

        small = []
        for round_ in range(3):
            self.db.put(b'50', int_to_bytes(round_))
            small.append(self.flush()['name'])

        self.db.compact_files(small, 0)

        self.assertIn(large, self.files())
        (merged,) = [f for f in self.files() if f != large]
        self.assertEqual(0, merged['level'])
        self.assertNotIn(merged['name'], small)
        self.assertEqual(b'2', self.db.get(b'50'))
        self.assertEqual(b'old', self.db.get(b'51'))

    def test_puts_the_result_into_the_output_level(self):
        names = []
        for round_ in range(2):
            self.db.put(int_to_bytes(round_), b'v')
            names.append(self.flush()['name'])

        self.db.compact_files(names, 1)

        (merged,) = self.files()
        self.assertEqual(1, merged['level'])
        self.assertEqual((b'0', b'1'), (merged['smallestkey'], merged['largestkey']))

    def test_returns_the_paths_of_the_files_it_wrote(self):
        names = []
        for round_ in range(2):
            self.db.put(int_to_bytes(round_), b'v')
            names.append(self.flush()['name'])

        written = self.db.compact_files(names, 1)

        (path,) = written
        self.assertIsInstance(path, str)
        self.assertTrue(os.path.isfile(path))
        (merged,) = self.files()
        self.assertEqual(merged['name'], '/' + os.path.basename(path))

        # A path names a file for the next call as well.
        self.db.compact_files(written, 2)
        self.assertEqual([2], [f['level'] for f in self.files()])

    def test_output_file_size_limit_splits_the_result(self):
        names = []
        for round_ in range(3):
            for x in range(100):  # 100 kB that do not compress
                self.db.put(int_to_bytes(1000 * round_ + x), os.urandom(1000))
            names.append(self.flush()['name'])

        written = self.db.compact_files(
            names, 1, output_file_size_limit=100 * 1000)

        self.assertGreater(len(written), 1)
        self.assertEqual(len(written), len(self.files()))

    def test_compresses_as_the_options_of_the_column_family_say(self):
        self.reopen(compression=rocksdb.CompressionType.no_compression)
        names = []
        for round_ in range(2):
            for x in range(100):  # 100 kB, next to nothing if compressed
                self.db.put(int_to_bytes(1000 * round_ + x), b'x' * 1000)
            names.append(self.flush()['name'])

        self.db.compact_files(names, 1)

        (merged,) = self.files()
        self.assertGreater(merged['size'], 200 * 1000)

    def test_fifo_compaction_style(self):
        self.reopen(compaction_style='fifo')
        names = []
        for round_ in range(3):
            self.db.put(int_to_bytes(round_), b'v')
            names.append(self.flush()['name'])

        # Nothing else merges these files, and there is only level 0.
        self.db.compact_range()
        self.assertEqual(set(names), {f['name'] for f in self.files()})
        with self.assertRaises(rocksdb.errors.InvalidArgument):
            self.db.compact_files(names, 1)

        self.db.compact_files(names, 0)

        (merged,) = self.files()
        self.assertEqual((b'0', b'2'), (merged['smallestkey'], merged['largestkey']))

    def test_column_family(self):
        handle = self.db.get_column_family(b'other')
        other = []
        for round_ in range(2):
            self.db.put((handle, b'k'), int_to_bytes(round_))
            self.db.put(b'k', int_to_bytes(round_))
            other.append(self.flush(b'other')['name'])
            self.flush()
        default = self.files()
        self.assertEqual(2, len(default))

        # They are files of that column family and of no other.
        with self.assertRaises(rocksdb.errors.InvalidArgument):
            self.db.compact_files(other, 1)

        self.db.compact_files(other, 1, column_family=handle)

        self.assertEqual([1], [f['level'] for f in self.files(b'other')])
        self.assertEqual(default, self.files())
        self.assertEqual(b'1', self.db.get((handle, b'k')))

    def two_files_with_values_to_merge(self):
        """To compact these two files RocksDB has to merge two values, which
        it does inside compact_files(), on the thread that calls it. Returns
        the merge operator and the names of the files."""
        operator = NotifyingCounter()
        self.reopen(merge_operator=operator)
        self.db.put(b'k', b'1')
        names = [self.flush()['name']]
        self.db.merge(b'k', b'2')
        names.append(self.flush()['name'])
        return operator, names

    def test_marks_the_files_while_it_compacts_them(self):
        operator, names = self.two_files_with_values_to_merge()
        self.assertEqual(
            [False, False], [f['being_compacted'] for f in self.files()])

        seen = []
        operator.inside_merge = lambda: seen.append(self.files())
        self.db.compact_files(names, 1)
        operator.inside_merge = None

        self.assertTrue(seen)
        for files in seen:
            self.assertEqual(
                dict.fromkeys(names, True),
                {f['name']: f['being_compacted'] for f in files})
        self.assertEqual([False], [f['being_compacted'] for f in self.files()])
        self.assertEqual(b'3', self.db.get(b'k'))

    def test_refuses_files_that_are_being_compacted(self):
        operator, names = self.two_files_with_values_to_merge()

        refused = []

        def compact_them_again():
            try:
                self.db.compact_files(names, 1)
            except rocksdb.errors.Aborted:
                refused.append(True)

        operator.inside_merge = compact_them_again
        self.db.compact_files(names, 1)
        operator.inside_merge = None

        self.assertTrue(refused)
        self.assertEqual([1], [f['level'] for f in self.files()])
        self.assertEqual(b'3', self.db.get(b'k'))

    def test_refuses_what_it_cannot_compact(self):
        self.db.put(b'k', b'v')
        name = self.flush()['name']

        for names, output_level in (
                ([], 1),                # nothing to compact
                (['/999999.sst'], 1),   # no such file
                ([name], 99)):          # no such level
            with self.subTest(names=names, output_level=output_level):
                with self.assertRaises(rocksdb.errors.InvalidArgument):
                    self.db.compact_files(names, output_level)

        self.assertEqual([name], [f['name'] for f in self.files()])

    def test_closed_db(self):
        self.db.put(b'k', b'v')
        name = self.flush()['name']
        self.db.close()
        with self.assertRaisesRegex(RuntimeError, 'closed DB'):
            self.db.compact_files([name], 1)


def compact_files_while_db_mutex_is_held(db_path):
    """Call compact_files() while RocksDB is inside the comparator with its DB
    mutex held. compact_files() has to wait for that mutex, and the comparator
    cannot return without the GIL."""
    def wait():
        time.sleep(1)  # by now the other thread waits for the DB mutex

    comparator = ActsInsideCall(wait)
    db = open_with_two_files_to_compact(db_path, comparator)
    names = [f['name'] for f in db.get_live_files_metadata()]
    assert len(names) == 2
    finished = []

    def compact_files():
        assert comparator.entered.wait(comparator.WAIT)
        try:
            db.compact_files(names, 1)
        except rocksdb.errors.Error:
            # compact_range() is compacting the files, or has done so.
            pass
        finished.append(True)

    other_thread = threading.Thread(target=compact_files)
    other_thread.start()
    comparator.act_in_next_call(on_other_thread=False)
    db.compact_range()
    other_thread.join()

    assert finished
    assert db.get(b'105') == b'1'
    db.close()


class TestCompactFilesWithDbMutexHeld(HangingScenarioTest):
    def test_compact_files_returns(self):
        self.assert_completes(
            compact_files_while_db_mutex_is_held,
            os.path.join(self.db_loc, 'test'))


class TestDBColumnFamilies(TestHelper):
    def setUp(self):
        TestHelper.setUp(self)
        opts = rocksdb.Options(create_if_missing=True)
        self.db = rocksdb.DB(
            os.path.join(self.db_loc, 'test'),
            opts,
        )

        self.cf_a = self.db.create_column_family(b'A', rocksdb.ColumnFamilyOptions())
        self.cf_b = self.db.create_column_family(b'B', rocksdb.ColumnFamilyOptions())

    def test_column_families(self):
        families = self.db.column_families
        names = [handle.name for handle in families]
        self.assertEqual([b'default', b'A', b'B'], names)
        for name in names:
            self.assertIn(self.db.get_column_family(name), families)

        self.assertEqual(
            names,
            rocksdb.list_column_families(
                os.path.join(self.db_loc, 'test'),
                rocksdb.Options(),
            )
        )

    def test_get_none(self):
        self.assertIsNone(self.db.get(b'k'))
        self.assertIsNone(self.db.get((self.cf_a, b'k')))
        self.assertIsNone(self.db.get((self.cf_b, b'k')))

    def test_put_get(self):
        key = (self.cf_a, b'k')
        self.db.put(key, b"v")
        self.assertEqual(b"v", self.db.get(key))
        self.assertIsNone(self.db.get(b"k"))
        self.assertIsNone(self.db.get((self.cf_b, b"k")))

    def test_multi_get(self):
        data = [
            (b'a', b'1default'),
            (b'b', b'2default'),
            (b'c', b'3default'),
            ((self.cf_a, b'a'), b'1a'),
            ((self.cf_a, b'b'), b'2a'),
            ((self.cf_a, b'c'), b'3a'),
            ((self.cf_b, b'a'), b'1b'),
            ((self.cf_b, b'b'), b'2b'),
            ((self.cf_b, b'c'), b'3b'),
        ]
        for value in data:
            self.db.put(*value)

        multi_get_lookup = [value[0] for value in data]

        ret = self.db.multi_get(multi_get_lookup)
        ref = {value[0]: value[1] for value in data}
        self.assertEqual(ref, ret)

    def test_delete(self):
        self.db.put((self.cf_a, b"a"), b"b")
        self.assertEqual(b"b", self.db.get((self.cf_a, b"a")))
        self.db.delete((self.cf_a, b"a"))
        self.assertIsNone(self.db.get((self.cf_a, b"a")))

    def test_write_batch(self):
        cfa = self.db.get_column_family(b"A")
        batch = rocksdb.WriteBatch()
        batch.put((cfa, b"key"), b"v1")
        batch.delete((self.cf_a, b"key"))
        batch.put((cfa, b"key"), b"v2")
        batch.put((cfa, b"key"), b"v3")
        batch.put((cfa, b"a"), b"1")
        batch.put((cfa, b"b"), b"2")

        self.db.write(batch)
        query = [(cfa, b"key"), (cfa, b"a"), (cfa, b"b")]
        ret = self.db.multi_get(query)

        self.assertEqual(b"v3", ret[query[0]])
        self.assertEqual(b"1", ret[query[1]])
        self.assertEqual(b"2", ret[query[2]])

    def test_key_may_exists(self):
        self.db.put((self.cf_a, b"a"), b'1')

        self.assertEqual(
            (False, None),
            self.db.key_may_exist((self.cf_a, b"x"))
        )
        self.assertEqual(
            (False, None),
            self.db.key_may_exist((self.cf_a, b'x'), fetch=True)
        )
        self.assertEqual(
            (True, None),
            self.db.key_may_exist((self.cf_a, b'a'))
        )
        self.assertEqual(
            (True, b'1'),
            self.db.key_may_exist((self.cf_a, b'a'), fetch=True)
        )

    def test_iter_keys(self):
        for x in range(300):
            self.db.put((self.cf_a, int_to_bytes(x)), int_to_bytes(x))

        it = self.db.iterkeys(self.cf_a)
        self.assertEqual([], list(it))

        it.seek_to_last()
        self.assertEqual([(self.cf_a, b'99')], list(it))

        ref = sorted([(self.cf_a, int_to_bytes(x)) for x in range(300)])
        it.seek_to_first()
        self.assertEqual(ref, list(it))

        it.seek(b'90')
        ref = sorted([(self.cf_a, int_to_bytes(x)) for x in range(90, 100)])
        self.assertEqual(ref, list(it))

    def test_iter_values(self):
        for x in range(300):
            self.db.put((self.cf_b, int_to_bytes(x)), int_to_bytes(x * 1000))

        it = self.db.itervalues(self.cf_b)
        self.assertEqual([], list(it))

        it.seek_to_last()
        self.assertEqual([b'99000'], list(it))

        ref = sorted([int_to_bytes(x) for x in range(300)])
        ref = [int_to_bytes(int(x) * 1000) for x in ref]
        it.seek_to_first()
        self.assertEqual(ref, list(it))

        it.seek(b'90')
        ref = [int_to_bytes(x * 1000) for x in range(90, 100)]
        self.assertEqual(ref, list(it))

    def test_iter_items(self):
        for x in range(300):
            self.db.put((self.cf_b, int_to_bytes(x)), int_to_bytes(x * 1000))

        it = self.db.iteritems(self.cf_b)
        self.assertEqual([], list(it))

        it.seek_to_last()
        self.assertEqual([((self.cf_b, b'99'), b'99000')], list(it))

        ref = sorted([int_to_bytes(x) for x in range(300)])
        ref = [((self.cf_b, x), int_to_bytes(int(x) * 1000)) for x in ref]
        it.seek_to_first()
        self.assertEqual(ref, list(it))

        it.seek(b'90')
        ref = [((self.cf_b, int_to_bytes(x)), int_to_bytes(x * 1000)) for x in range(90, 100)]
        self.assertEqual(ref, list(it))

    def test_reverse_iter(self):
        for x in range(100):
            self.db.put((self.cf_a, int_to_bytes(x)), int_to_bytes(x * 1000))

        it = self.db.iteritems(self.cf_a)
        it.seek_to_last()

        ref = reversed(sorted([(self.cf_a, int_to_bytes(x)) for x in range(100)]))
        ref = [(x, int_to_bytes(int(x[1]) * 1000)) for x in ref]

        self.assertEqual(ref, list(reversed(it)))

    def test_snapshot(self):
        cfa = self.db.get_column_family(b'A')
        self.db.put((cfa, b"a"), b"1")
        self.db.put((cfa, b"b"), b"2")

        snapshot = self.db.snapshot()
        self.db.put((cfa, b"a"), b"2")
        self.db.delete((cfa, b"b"))

        it = self.db.iteritems(cfa)
        it.seek_to_first()
        self.assertEqual({(cfa, b'a'): b'2'}, dict(it))

        it = self.db.iteritems(cfa, snapshot=snapshot)
        it.seek_to_first()
        self.assertEqual({(cfa, b'a'): b'1', (cfa, b'b'): b'2'}, dict(it))

    def test_get_property(self):
        for x in range(300):
            x = int_to_bytes(x)
            self.db.put((self.cf_a, x), x)

        self.assertEqual(b"300",
                         self.db.get_property(b'rocksdb.estimate-num-keys',
                                              self.cf_a))
        self.assertIsNone(self.db.get_property(b'does not exsits',
                                               self.cf_a))

    def test_compact_range(self):
        for x in range(10000):
            x = int_to_bytes(x)
            self.db.put((self.cf_b, x), x)

        self.db.compact_range(column_family=self.cf_b)

    # --- multi-column-family iterators ------------------------------------
    #
    # iterskeys/itersvalues/itersitems open one iterator per column family
    # (via NewIterators). Each CF gets the same keys but distinct values so a
    # wrong per-CF binding cannot hide behind matching data.

    def _fill_two_cfs(self):
        for k, v in ((b'1', b'a1'), (b'2', b'a2'), (b'3', b'a3')):
            self.db.put((self.cf_a, k), v)
        for k, v in ((b'1', b'b1'), (b'2', b'b2'), (b'3', b'b3')):
            self.db.put((self.cf_b, k), v)

    def test_iters_keys(self):
        self._fill_two_cfs()

        its = self.db.iterskeys([self.cf_a, self.cf_b])
        self.assertEqual(2, len(its))
        it_a, it_b = its
        it_a.seek_to_first()
        it_b.seek_to_first()
        keys_a = list(it_a)
        keys_b = list(it_b)

        self.assertEqual(
            [(self.cf_a, b'1'), (self.cf_a, b'2'), (self.cf_a, b'3')], keys_a)
        self.assertEqual(
            [(self.cf_b, b'1'), (self.cf_b, b'2'), (self.cf_b, b'3')], keys_b)

        # A keys iterator yields (handle, key) 2-tuples whose second element is
        # the raw key bytes. (When iterskeys was shadowed by a mis-named items
        # iterator it yielded ((handle, key), value) instead, so element [1]
        # was the inner tuple rather than bytes.)
        first = keys_a[0]
        self.assertIsInstance(first, tuple)
        self.assertEqual(2, len(first))
        self.assertEqual(self.cf_a, first[0])
        self.assertIsInstance(first[1], bytes)

    def test_iters_values(self):
        self._fill_two_cfs()

        its = self.db.itersvalues([self.cf_a, self.cf_b])
        self.assertEqual(2, len(its))
        it_a, it_b = its
        it_a.seek_to_first()
        it_b.seek_to_first()
        # A values iterator yields bare value bytes (no column-family handle).
        self.assertEqual([b'a1', b'a2', b'a3'], list(it_a))
        self.assertEqual([b'b1', b'b2', b'b3'], list(it_b))

    def test_iters_items(self):
        self._fill_two_cfs()

        # itersitems did not exist before the iterskeys/itersitems fix; calling
        # it raised AttributeError.
        its = self.db.itersitems([self.cf_a, self.cf_b])
        self.assertEqual(2, len(its))
        it_a, it_b = its
        it_a.seek_to_first()
        it_b.seek_to_first()
        self.assertEqual(
            [((self.cf_a, b'1'), b'a1'),
             ((self.cf_a, b'2'), b'a2'),
             ((self.cf_a, b'3'), b'a3')],
            list(it_a))
        self.assertEqual(
            [((self.cf_b, b'1'), b'b1'),
             ((self.cf_b, b'2'), b'b2'),
             ((self.cf_b, b'3'), b'b3')],
            list(it_b))

    # --- drop_column_family ------------------------------------------------

    def test_drop_column_family(self):
        self.db.put((self.cf_b, b'k'), b'v')
        self.assertEqual(b'v', self.db.get((self.cf_b, b'k')))
        self.assertTrue(self.cf_b.is_valid)

        self.db.drop_column_family(self.cf_b)

        # The handle is invalidated and removed from the live listing.
        self.assertFalse(self.cf_b.is_valid)
        names = [h.name for h in self.db.column_families]
        self.assertEqual([b'default', b'A'], names)

        # Using the dropped handle raises -- the Python weakref guard in
        # get_handle() fires before any RocksDB call.
        self.assertRaises(ValueError, self.db.put, (self.cf_b, b'x'), b'y')
        self.assertRaises(ValueError, self.db.get, (self.cf_b, b'k'))

    def test_flush(self):
        self.db.put((self.cf_a, b'a'), b'1')
        self.db.put((self.cf_b, b'b'), b'2')

        self.db.flush(self.cf_a)

        # Only that column family is written out.
        files = self.db.get_live_files_metadata()
        self.assertEqual([b'A'], [f['column_family_name'] for f in files])
        self.assertEqual(
            b'1', self.db.get_property(
                b'rocksdb.num-entries-active-mem-table', self.cf_b))

    # --- per-column-family metadata ---------------------------------------

    def test_column_family_meta_data(self):
        for x in range(10000):
            x = int_to_bytes(x)
            self.db.put((self.cf_a, x), x)
        self.db.compact_range(column_family=self.cf_a)

        meta = self.db.get_column_family_meta_data(self.cf_a)
        self.assertEqual(
            {'name', 'size', 'file_count', 'levels'}, set(meta.keys()))
        self.assertEqual(b'A', meta['name'])
        self.assertIsInstance(meta['size'], int)
        self.assertGreater(meta['size'], 0)
        self.assertIsInstance(meta['file_count'], int)
        self.assertGreaterEqual(meta['file_count'], 1)

        # Every file belongs to that column family, and the others have none.
        files = self.db.get_live_files_metadata()
        self.assertEqual(meta['file_count'], len(files))
        self.assertEqual({b'A'}, {f['column_family_name'] for f in files})
        self.assertEqual(
            0, self.db.get_column_family_meta_data(self.cf_b)['file_count'])

