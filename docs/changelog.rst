Changelog
*********

Version 3.0
-----------

RocksDB 11 and Python 3.15 release: the supported and tested ranges are now
RocksDB 8.x–11.x and CPython 3.11–3.15. The major version number changes
because two of the changes are backwards-incompatible; they are listed under
"Backwards-incompatible changes" below.

* **RocksDB 11.x is supported** (tested on 11.0 and 11.14). RocksDB 11 removed
  the ``DB::Open()`` overloads the binding used; the DB is now opened through
  whichever overload the RocksDB being compiled against provides, so one source
  tree builds against the whole range.
* **Python 3.15 is supported**, including the free-threaded ``3.15t`` build.
  No source change was needed. CI now tests 3.15, and its free-threaded leg
  moved from 3.14t to 3.15t; the ThreadSanitizer run stays on 3.14t.
* **``DB.compact_files()`` is new.** It merges just the table files it is
  given, into a level of choice. ``DB.compact_range()`` can only compact
  everything that holds keys of a range, which rewrites a large file to get rid
  of a few small ones, and merges nothing at all under FIFO compaction. It is
  for programs that decide themselves what is compacted and when.

  * To choose the files, ``DB.get_live_files_metadata()`` now names the
    column family of every file (``column_family_name``) and tells whether a
    compaction is reading it (``being_compacted``), and
    ``DB.get_column_family_meta_data()`` lists the files of every level
    (``levels``) next to the ``name`` of the column family.
  * A file that is being compacted already is refused with the new
    ``rocksdb.errors.Aborted``. Every operation that RocksDB aborts raises it
    now; that was a plain ``Exception`` saying "Unknown error".
* **``DB.flush()`` is new.** It writes what a column family still holds in
  memory into a table file when the program wants it, with ``wait=False`` in
  the background. RocksDB otherwise does that when the memtable is full.
* **Deadlocks with Python callbacks are fixed.** RocksDB calls a Python
  comparator, merge operator or prefix extractor from its own threads, the
  comparator even while it holds its internal DB mutex. In a few places the
  binding still waited for RocksDB with the GIL held, so that neither side
  could continue:

  * ``DB.compact_range()`` never returned once RocksDB had to call one of
    these callbacks to carry it out.
  * With a Python comparator, ``DB.close()``, ``DB.drop_column_family()``,
    opening a DB and destroying an iterator could hang while RocksDB was
    picking a compaction. On free-threaded builds this needed a garbage
    collection at the same moment, and happened far more often with recent
    RocksDB 11 releases, which lock that mutex whenever an iterator is
    destroyed.
  * A DB, iterator or snapshot that Python's garbage collector happened to
    free inside one of these callbacks was given back to RocksDB right there,
    on the thread that held the DB mutex or was doing the DB's background
    work, which then waited for itself. Such a release is now postponed; the
    next call that creates a DB, an iterator or a snapshot or that closes a DB
    carries it out, and the exit of the interpreter does at the latest.
  * A process did not exit when a DB with one of these callbacks was still
    open and RocksDB was flushing or compacting while the interpreter shut
    down. A thread that needs the interpreter at that point never continues,
    and RocksDB waits for its threads when the process exits, as does a DB
    that is finalized during the shutdown. When the interpreter exits, the
    binding now ends the background work of every DB that is still open. It
    does not close them; see :doc:`thread_safety`.

  The GIL is now released around every RocksDB call that can wait. For the
  same reason :py:func:`rocksdb.repair_db` and opening a
  :py:class:`rocksdb.BackupEngine` no longer block other Python threads.
* **A DB that Python's cycle collector frees is closed.** A DB that was never
  closed and sat in a reference cycle stayed open until the process ended,
  with its ``LOCK`` file held and its background threads running: the
  collector clears the objects of a cycle before it deallocates them, and
  closing failed silently on the cleared state. The same happened when only
  an iterator or a snapshot in a cycle kept the DB alive. The DB now keeps
  track of its RocksDB iterators and snapshots itself and is torn down in
  ``__del__``, before anything is cleared.
* **Closing a DB frees its memory.** ``DB.close()`` closed the RocksDB DB
  object and never deleted it, which left about 100 kB behind for every DB
  that a process had opened and closed, and about 200 kB for every
  ``TransactionDB``.
* ``next()`` on a reversed iterator whose DB has been closed raises
  ``RuntimeError`` like the other iterators, instead of crashing the
  interpreter. So does ``BackupEngine.create_backup()`` for a DB that has
  been closed.
* **``get()`` on an iterator that points at no entry returns** ``None``:
  before the first seek, once the iterator has moved past either end, and
  after a seek that found nothing. It read from RocksDB regardless, which
  aborted the interpreter with some builds of RocksDB (Debian's 9.10) and
  returned made-up data with others.
* **``None`` in place of one of the binding's objects raises** ``TypeError``
  instead of crashing the interpreter: as the options of ``DB``,
  ``TransactionDB``, ``repair_db()`` and ``list_column_families()``, in
  ``DB.write()``, ``DB.create_column_family()`` and
  ``BackupEngine.create_backup()``, and when assigned to ``table_factory`` or
  ``memtable_factory``. A ``TransactionDB`` opened without ``tdb_opts``
  crashed as well; it now gets default ``TransactionDBOptions``.

Backwards-incompatible changes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

* ``rocksdb.Options.skip_checking_sst_file_sizes_on_db_open`` **was removed**,
  on every RocksDB version. RocksDB 11 deleted the option, and it had been
  ignored since RocksDB 10.5 (SST file sizes are always checked, in parallel,
  when the DB is opened). Code that still sets it now gets an
  ``AttributeError`` and should simply drop the assignment.
* **The classes in** ``rocksdb.interfaces`` **now enforce their methods.** They
  were declared abstract with a Python 2 spelling that Python 3 ignores, so a
  subclass missing a required method was accepted and failed only once RocksDB
  called it (a comparator without ``compare`` made the first ``put`` fail with
  ``RuntimeError: an integer is required``). Instantiating such a subclass now
  raises a ``TypeError`` naming the missing method. Required are ``compare``
  and ``name`` for a :py:class:`~rocksdb.interfaces.Comparator`; ``merge`` and
  ``name`` for an :py:class:`~rocksdb.interfaces.AssociativeMergeOperator`;
  ``full_merge``, ``partial_merge`` and ``name`` for a
  :py:class:`~rocksdb.interfaces.MergeOperator`; ``name``, ``transform`` and
  ``in_domain`` for a :py:class:`~rocksdb.interfaces.SliceTransform`.

  A :py:class:`~rocksdb.interfaces.MergeOperator` without ``partial_merge``
  used to work, with an error in the ``LOG`` file of the DB for every partial
  merge that RocksDB attempted. It has to define the method now. Returning
  ``(False, None)`` from it tells RocksDB that two operands cannot be combined,
  and the result is the same as before.

Other changes
~~~~~~~~~~~~~

* ``in_range`` is no longer part of
  :py:class:`rocksdb.interfaces.SliceTransform`. RocksDB never called it and
  RocksDB 11 removed its C++ counterpart. Prefix extractors that still define
  ``in_range`` keep working; the method is just unused.
* Not a change in the binding, but visible through it: **RocksDB 11.5 changed
  its default compression from Snappy to LZ4.** With RocksDB 11.5 or newer,
  :py:attr:`rocksdb.ColumnFamilyOptions.compression` therefore defaults to
  ``lz4_compression`` and newly written SST files of column families that do
  not set it explicitly are LZ4-compressed. Existing data stays readable.

Version 2.4
-----------

* **RocksDB's encryption-at-rest framework is exposed.** A database can be
  opened through an encrypted environment:
  :py:class:`rocksdb.EncryptionProvider` (loads any provider registered in
  your librocksdb, e.g. from the encfs/ippcp plugins),
  :py:class:`rocksdb.EncryptedEnv`, the new :py:attr:`rocksdb.Options.env`
  attribute and an ``env=`` parameter on :py:class:`rocksdb.BackupEngine`.
  The binding ships no cryptography of its own; stock RocksDB only bundles a
  test-grade CTR/ROT13 provider, and constructing it emits a
  :py:exc:`UserWarning`. See :doc:`api/encryption` for details and caveats.
  The env a DB is opened with is pinned by the DB, so it can never be freed
  while still in use.

Version 2.3
-----------

Free-threading release: the extension now runs on the free-threaded ("nogil")
builds of CPython, and the DB lifecycle and the C++ callback trampolines were
hardened so a single :py:class:`rocksdb.DB` is safe to share across threads. See
:doc:`thread_safety` for the full model and the sharing contract.

Free-threading support
~~~~~~~~~~~~~~~~~~~~~~~~

* **The extension is declared free-threading compatible.** Importing ``rocksdb``
  on a free-threaded interpreter (CPython 3.13t/3.14t) no longer re-enables the
  GIL, so the binding actually runs without it. CI now exercises the suite on
  free-threaded 3.14t, including a ThreadSanitizer leg that fails on any
  unsuppressed data race.
* **A single** :py:class:`rocksdb.DB` / :py:class:`rocksdb.TransactionDB`
  **is now safe to use concurrently.** The data path (``get`` / ``put`` /
  ``delete`` / ``write`` / ``multi_get`` / ``key_may_exist``) runs lock-free on
  RocksDB's own thread-safety, while open/close and column-family management are
  serialized per DB by an internal reentrant lock. Concurrent and repeated
  ``close()`` (including a garbage-collected ``__dealloc__`` on another thread)
  is safe and idempotent.
* **Custom Python comparators, merge operators and slice transforms are safe
  under concurrency.** The C++ trampolines that call back into Python now hold a
  counted reference to their Python context object, so concurrent use no longer
  races against it being collected.
* Reads of :py:class:`rocksdb.Options` / column-family handles that previously
  had a check-then-use race were made atomic.

Bug fixes
~~~~~~~~~

* **Closing a DB with a live iterator or snapshot no longer aborts the
  process.** An open iterator pins a column-family ``SuperVersion``, so
  ``DB::Close()`` tripped ``ColumnFamilySet::~ColumnFamilySet(): Assertion
  'last_ref' failed``; a live snapshot dereferenced an already-cleared handle and
  segfaulted. ``close()`` now drains outstanding iterators and snapshots first,
  and using an iterator after ``close()`` raises cleanly instead of crashing.

Internal
~~~~~~~~

* Dropped the requirement to also stay compilable under Debian's system Cython
  3.0.11; the build now requires **Cython >= 3.2.5, < 4**, freeing the sources to
  use free-threading primitives (``freethreading_compatible``, ``pymutex``,
  ``critical_section``).

Version 2.2
-----------

Build-hardening release: the build now refuses a RocksDB *newer* than the tested
range as well, not only an older one.

* **The build now also fails fast on a RocksDB newer than the tested range.**
  Previously an *older*-than-supported RocksDB aborted the build but a
  newer-than-tested major merely warned. Both ``setup.py`` and the
  ``rocksdb/cpp/version_check.hpp`` compile-time backstop now refuse a major
  newer than the tested range (currently 10.x) as well, since building against
  an untested RocksDB is risky. The range is set by ``MIN_ROCKSDB`` /
  ``MAX_TESTED_ROCKSDB_MAJOR`` in ``setup.py``.

Version 2.1
-----------

Bug-fix release that also lowers the minimum supported RocksDB to 8.x and makes
the build fail fast on an unsupported RocksDB.

Bug fixes
~~~~~~~~~

* **Fixed** ``rocksdb.DB.iterskeys`` **on column families.** A duplicate method
  definition shadowed the real one, so calling ``iterskeys`` with a list of
  column-family handles returned *items* iterators (yielding ``(key, value)``
  pairs) instead of keys iterators. It now correctly returns keys iterators.
* **Added** ``rocksdb.DB.itersitems``, the multi-column-family items iterator
  that the shadowed definition above was meant to provide; it was previously
  unreachable (raised ``AttributeError``).
* **Operating on a closed database now raises** ``RuntimeError`` **instead of
  crashing.** Calling ``put`` / ``get`` / ``delete`` / iterator / etc. after
  ``rocksdb.DB.close()`` previously dereferenced a NULL pointer and segfaulted;
  it now raises a clean exception, and ``close()`` is safe to call more than once.
* **Fixed a double-close in** ``rocksdb.TransactionDB``. ``close()`` did not reset
  its internal handle, so the underlying ``TransactionDB::Close()`` ran twice
  (the explicit ``close()`` plus the one in ``__dealloc__``), risking a crash.

RocksDB version support
~~~~~~~~~~~~~~~~~~~~~~~~~

* **Lowered the minimum supported RocksDB to 8.x** (from 9). The binding builds
  and passes the test suite against RocksDB 8.9, so the supported/tested range is
  now 8.x–10.x.
* **The build now fails fast on an unsupported RocksDB.** ``setup.py`` detects the
  RocksDB version (via ``pkg-config`` / ``<rocksdb/version.h>``) and aborts with a
  clear message when it is older than the supported floor, instead of breaking
  later with an opaque compiler error. A version newer than the tested range only
  warns. The force-included ``rocksdb/cpp/version_check.hpp`` is a compile-time
  backstop for when the version cannot be detected before compiling.

Version 2.0
-----------

Modernization release: builds and passes the test suite against current
RocksDB (tested on 9.10 and 10.10), CPython 3.11–3.14, and Cython 3.

Requirements
~~~~~~~~~~~~

* Requires **RocksDB >= 9**. The extension is compiled with ``-std=c++20``
  because the RocksDB 10.x headers use C++20 features, so a C++20-capable
  compiler is required.
* Requires **CPython 3.11–3.14**; Python 3.10 and earlier are no longer
  supported.
* Building from source requires **Cython >= 3.2.5** and **setuptools >= 80**
  (declared in ``pyproject.toml``).

Backwards-incompatible changes
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

These follow the removal of the corresponding APIs from upstream RocksDB:

* **Custom Python filter policies are no longer supported.** RocksDB removed the
  legacy ``FilterPolicy::CreateFilter``/``KeyMayMatch`` ("v1") interface, so
  ``rocksdb.interfaces.FilterPolicy`` has been removed and passing a custom
  filter object to :py:class:`rocksdb.BlockBasedTableFactory` now raises
  ``TypeError``. The built-in :py:class:`rocksdb.BloomFilterPolicy` is still
  supported; its ``bits_per_key`` argument is now a float.
* :py:class:`rocksdb.BlockBasedTableFactory` no longer accepts the
  ``hash_index_allow_collision`` or ``block_cache_compressed`` keyword
  arguments (both removed from RocksDB).
* The following :py:class:`rocksdb.Options` attributes were removed because the
  underlying RocksDB fields were deleted: ``base_background_compactions``,
  ``max_background_compactions``, ``new_table_reader_for_compaction_inputs``,
  ``preserve_deletes``, ``access_hint_on_compaction_start`` (and the
  ``AccessHint`` enum), ``max_mem_compaction_level``,
  ``random_access_max_buffer_size``, and ``fail_if_options_file_error`` (the
  last two were removed in RocksDB 10.x).
* The ``zstdnotfinal_compression`` :py:class:`rocksdb.CompressionType` was
  removed (RocksDB 10.x deleted the ``kZSTDNotFinalCompression`` enumerator);
  use ``zstd_compression`` instead.

Internal
~~~~~~~~

* Migrated the Cython sources to Cython 3: callbacks invoked from C++
  (comparator, merge operator, slice transform) are now declared ``noexcept``
  so that exceptions raised in Python are reported as Python exceptions instead
  of unwinding into C++.
* Fixed error-message propagation from callbacks under Python 3 (the previous
  ``<bytes>str(...)`` cast produced garbage on Python 3).
* Updated the BackupEngine bindings to the modern header
  (``rocksdb/utilities/backup_engine.h``) and ``BackupEngineOptions`` type.
* Reworked the CI matrix and wheel build for Python 3.11–3.14 and RocksDB 9/10.
* The documentation is now built and published by a GitHub Actions workflow to
  GitHub Pages (https://f321x.github.io/python-rocksdb/), replacing the old
  readthedocs.org site. It renders with Sphinx's bundled default theme.

Version 0.8
-----------

Yet Another Fork, started by `Martina Ferrari`_, collecting loose commits from the
many forks of the original project. Summary of commits:

* Alexander Böhn
  
  * Allow :py:class:`rocksdb.DB` instances to be manually closed.

* `@iFA88`_
 
  * Many tidying changes.
  * Added support for many parameters in different interfaces.
  * Create statistics.pxd
  * Fixing closing

* `Andrey Martyanov`_

  * Build wheel packages
  * Update README with simplified installation procedure

* `Martina Ferrari`_

  * Fix a few typos.
  * Add as_dict option to multi_get.
  * Update README, set myself as current author/maintainer, and move most
    of setup.py to the configuration file.

Version 0.7
-----------

Version released by `Ming-Hsuan-Tu`_; summary of commits:

* `Ming-Hsuan-Tu`_

  * remove full_scan_mode
  * change default compaction_pri

* meridianz

  * Docs: fix typo in installation command line

* Roman Zeyde

  * Remove `fetch=False` unsupported keyword from
    db.iter{items,keys,values} documentation

* Abhiram R

  * Modified docs to export CPLUS_INCLUDE_PATH, LD_LIBRARY_PATH and
    LIBRARY_PATH correctly even if they weren't originally assigned
  * Added liblz4-dev as a package to be installed

* Jason Fried

  * Column Family Support. Add support for Column Families in a runtime
    safe way. Add unittests to test functionality Insure all unittests are
    passing. Cleaned up unittests to not use a fixed directory in tmp, but
    use tempfile

Version 0.6
-----------

Version released by `Ming-Hsuan-Tu`_; summary of commits:

* `Ming-Hsuan-Tu`_

  * now support rocksdb 5.3.0
  * Merge options source_compaction_factor, max_grandparent_overlap_bytes
    and expanded_compaction_factor into max_compaction_bytes
  * add default merge operator
  * add compaction_pri
  * add seekForPrev
  * update the usage of default operators
  * fix memtable_factory crash
  * add testcase for memtable

* George Mossessian

  * allow snappy_compression as a default option in
    test_options.py::TestOptions::test_simple

* RIMPY BHAROT

  * Update installation.rst. Missing steps need to be added for clean
    installation.

* Chris Hager

  * OSX support for 'pip install'

* Mehdi Abaakouk

  * Allow to compile the extension everywhere.


Version 0.5
-----------

Last version released by `Stephan Hofmockel`_; summary of commits:

* Remove prints from the tests.
* Use another compiler flag wich works for clang and gcc.
* Wrap the `RepairDB` function.
* Get rid of this `extension_defaults` variable.
* Only `cythonize` if Cython is installed.
* Add the `.hpp` `.pxd` `.pyx` files for the sdist.
* Rename `README.md` to `README.rst` so `setup.py` can pick it up.
* Update the installation page by mentioning a "system wide" rocksdb
  installation.
* Improve the `README.rst` by adding a quick install/using guide.
* Don't set a theme explicitly. Let `readthedocs` decide itself.
* Change API of `compact_range` to be compatible with the change of
  rocksdb.
* No need for the `get_ob` methods on PyCache.
* Add `row_cache` to options.
* Document the new `row_cache` option.
* Update the versions (python, rocksdb) `pyrocksdb` 0.4 was tested with.
* Mention in the changelog that this version is avaialable on pypi.

Version 0.4
-----------
This version works with RocksDB v3.12.

* Added :py:func:`repair_db`.
* Added :py:meth:`rocksdb.Options.row_cache`
* Publish to pypi.

Backward Incompatible Changes:
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

* Changed API of :py:meth:`rocksdb.DB.compact_range`.

    * Only allow keyword arguments.
    * Changed ``reduce_level`` to ``change_level``.
    * Add new argument called ``bottommost_level_compaction``.


Version 0.3
-----------
This version works with RocksDB version v3.11.

Backward Incompatible Changes:
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

**Prefix Seeks:**

According to this page https://github.com/facebook/rocksdb/wiki/Prefix-Seek-API-Changes,
all the prefix related parameters on ``ReadOptions`` are removed.
Rocksdb realizes now if ``Options.prefix_extractor`` is set and uses then
prefix-seeks automatically. This means the following changes on pyrocksdb.

* DB.iterkeys, DB.itervalues, DB.iteritems have *no* ``prefix`` parameter anymore.
* DB.get, DB.multi_get, DB.key_may_exist, DB.iterkeys, DB.itervalues, DB.iteritems
  have *no* ``prefix_seek`` parameter anymore.

Which means all the iterators walk now always to the *end* of the database.
So if you need to stay within a prefix, write your own code to ensure that.
For DB.iterkeys and DB.iteritems ``itertools.takewhile`` is a possible solution. ::

    from itertools import takewhile

    it = self.db.iterkeys()
    it.seek(b'00002')
    print list(takewhile(lambda key: key.startswith(b'00002'), it))

    it = self.db.iteritems()
    it.seek(b'00002')
    print dict(takewhile(lambda item: item[0].startswith(b'00002'), it))

**SST Table Builders:**

* Removed ``NewTotalOrderPlainTableFactory``, because rocksdb drops it too.

**Changed Options:**

In newer versions of rocksdb a bunch of options were moved or removed.

* Rename ``bloom_bits_per_prefix`` of :py:class:`rocksdb.PlainTableFactory` to ``bloom_bits_per_key``
* Removed ``Options.db_stats_log_interval``.
* Removed ``Options.disable_seek_compaction``
* Moved ``Options.no_block_cache`` to ``BlockBasedTableFactory``
* Moved ``Options.block_size`` to ``BlockBasedTableFactory``
* Moved ``Options.block_size_deviation`` to ``BlockBasedTableFactory``
* Moved ``Options.block_restart_interval`` to ``BlockBasedTableFactory``
* Moved ``Options.whole_key_filtering`` to ``BlockBasedTableFactory``
* Removed ``Options.table_cache_remove_scan_count_limit``
* Removed rm_scan_count_limit from ``LRUCache``


New:
~~~~
* Make CompactRange available: :py:meth:`rocksdb.DB.compact_range`
* Add init options to :py:class:`rocksdb.BlockBasedTableFactory`
* Add more option to :py:class:`rocksdb.PlainTableFactory`
* Add :py:class:`rocksdb.WriteBatchIterator`
* add :py:attr:`rocksdb.CompressionType.lz4_compression`
* add :py:attr:`rocksdb.CompressionType.lz4hc_compression`


Version 0.2
-----------

This version works with RocksDB version 2.8.fb. Now you have access to the more
advanced options of rocksdb. Like changing the memtable or SST representation.
It is also possible now to enable *Universal Style Compaction*.

* Fixed `issue 3 <https://github.com/stephan-hof/pyrocksdb/pull/3>`_.
  Which fixed the change of prefix_extractor from raw-pointer to smart-pointer.

* Support the new :py:attr:`rocksdb.Options.verify_checksums_in_compaction` option.

* Add :py:attr:`rocksdb.Options.table_factory` option. So you could use the new
  'PlainTableFactories' which are optimized for in-memory-databases.

  * https://github.com/facebook/rocksdb/wiki/PlainTable-Format
  * https://github.com/facebook/rocksdb/wiki/How-to-persist-in-memory-RocksDB-database%3F

* Add :py:attr:`rocksdb.Options.memtable_factory` option.

* Add options :py:attr:`rocksdb.Options.compaction_style` and
  :py:attr:`rocksdb.Options.compaction_options_universal` to change the
  compaction style.

* Update documentation to the new default values

  * allow_mmap_reads=true
  * allow_mmap_writes=false
  * max_background_flushes=1
  * max_open_files=5000
  * paranoid_checks=true
  * disable_seek_compaction=true
  * level0_stop_writes_trigger=24
  * level0_slowdown_writes_trigger=20

* Document new property names for :py:meth:`rocksdb.DB.get_property`.

Version 0.1
-----------

Initial version. Works with rocksdb version 2.7.fb.

 .. _`Martina Ferrari`: https://github.com/NightTsarina/
 .. _`Andrey Martyanov`: https://github.com/martyanov/
 .. _`@iFA88`: https://github.com/iFA88/
 .. _`Ming-Hsuan-Tu`: https://github.com/twmht/
 .. _`Stephan Hofmockel`: https://github.com/stephan-hof/
