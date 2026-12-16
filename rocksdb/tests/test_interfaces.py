import unittest

from rocksdb import interfaces


class TestInterfacesAreAbstract(unittest.TestCase):
    """The interfaces users subclass state which methods RocksDB calls back
    into. A subclass that leaves one out has to be refused when it is
    instantiated, not at some later point from inside a RocksDB callback."""

    # interface -> exactly the methods a subclass has to provide
    REQUIRED = {
        interfaces.Comparator: ('compare', 'name'),
        interfaces.AssociativeMergeOperator: ('merge', 'name'),
        interfaces.MergeOperator: ('full_merge', 'partial_merge', 'name'),
        interfaces.SliceTransform: ('name', 'transform', 'in_domain'),
    }

    @staticmethod
    def _subclass(interface, methods):
        return type(
            'Sub' + interface.__name__,
            (interface,),
            {method: (lambda self, *args: None) for method in methods})

    def test_complete_subclass_can_be_instantiated(self):
        for interface, methods in self.REQUIRED.items():
            with self.subTest(interface=interface.__name__):
                self._subclass(interface, methods)()

    def test_subclass_missing_a_method_is_refused(self):
        for interface, methods in self.REQUIRED.items():
            for missing in methods:
                with self.subTest(interface=interface.__name__, missing=missing):
                    incomplete = self._subclass(
                        interface, [m for m in methods if m != missing])
                    with self.assertRaisesRegex(TypeError, missing):
                        incomplete()

    def test_interface_itself_cannot_be_instantiated(self):
        for interface in self.REQUIRED:
            with self.subTest(interface=interface.__name__):
                self.assertRaises(TypeError, interface)
