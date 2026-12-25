import os

import pytest

from tinydb import TinyDB
from tinydb.middlewares import CachingMiddleware
from tinydb.storages import MemoryStorage, JSONStorage

doc = {'none': [None, None], 'int': 42, 'float': 3.1415899999999999,
       'list': ['LITE', 'RES_ACID', 'SUS_DEXT'],
       'dict': {'hp': 13, 'sp': 5},
       'bool': [True, False, True, False]}


def test_caching(storage):
    # Write contents
    storage.write(doc)

    # Verify contents
    assert doc == storage.read()


def test_caching_read():
    db = TinyDB(storage=CachingMiddleware(MemoryStorage))
    assert db.all() == []


def test_caching_write_many(storage):
    storage.WRITE_CACHE_SIZE = 3

    # Storage should be still empty
    assert storage.memory is None

    # Write contents
    for x in range(2):
        storage.write(doc)
        assert storage.memory is None  # Still cached

    storage.write(doc)

    # Verify contents: Cache should be emptied and written to storage
    assert storage.memory


def test_caching_flush(storage):
    # Write contents
    for _ in range(CachingMiddleware.WRITE_CACHE_SIZE - 1):
        storage.write(doc)

    # Not yet flushed...
    assert storage.memory is None

    storage.write(doc)

    # Verify contents: Cache should be emptied and written to storage
    assert storage.memory


def test_caching_flush_manually(storage):
    # Write contents
    storage.write(doc)

    storage.flush()

    # Verify contents: Cache should be emptied and written to storage
    assert storage.memory


def test_caching_write(storage):
    # Write contents
    storage.write(doc)

    storage.close()

    # Verify contents: Cache should be emptied and written to storage
    assert storage.storage.memory


def test_nested():
    storage = CachingMiddleware(MemoryStorage)
    storage()  # Initialization

    # Write contents
    storage.write(doc)

    # Verify contents
    assert doc == storage.read()


def test_caching_json_write(tmpdir):
    path = str(tmpdir.join('test.db'))

    with TinyDB(path, storage=CachingMiddleware(JSONStorage)) as db:
        db.insert({'key': 'value'})

    # Verify database filesize
    statinfo = os.stat(path)
    assert statinfo.st_size != 0

    # Assert JSON file has been closed
    assert db._storage._handle.closed

    del db

    # Reopen database
    with TinyDB(path, storage=CachingMiddleware(JSONStorage)) as db:
        assert db.all() == [{'key': 'value'}]


def test_caching_rejects_use_after_close(tmpdir):
    path = str(tmpdir.join('closed.db'))
    db = TinyDB(path, storage=CachingMiddleware(JSONStorage))
    db.insert({'key': 'value'})
    db.close()

    with pytest.raises(ValueError, match='closed'):
        db.insert({'key': 'again'})

    with pytest.raises(ValueError, match='closed'):
        db.all()

    with TinyDB(path, storage=CachingMiddleware(JSONStorage)) as reopened:
        assert reopened.all() == [{'key': 'value'}]


def test_caching_write_rolls_back_on_flush_error():
    class FailingStorage:
        def __init__(self):
            self.fail = False
            self.memory = None

        def read(self):
            return self.memory

        def write(self, data):
            if self.fail:
                raise OSError('disk full')
            self.memory = data

        def close(self):
            pass

    storage = CachingMiddleware(FailingStorage)
    storage()
    storage.WRITE_CACHE_SIZE = 2

    first = {'step': 1}
    second = {'step': 2}

    storage.write(first)
    assert storage.cache == first
    assert storage._cache_modified_count == 1

    storage.storage.fail = True
    with pytest.raises(OSError, match='disk full'):
        storage.write(second)

    assert storage.cache == first
    assert storage._cache_modified_count == 1
    assert storage.storage.memory is None

    # A subsequent write after the underlying error clears should succeed cleanly
    storage.storage.fail = False
    storage.write(second)
    assert storage.storage.memory == second
    assert storage._cache_modified_count == 0

