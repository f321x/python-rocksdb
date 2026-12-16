from abc import ABC
from abc import abstractmethod


class Comparator(ABC):
    @abstractmethod
    def compare(self, a, b):
        pass

    @abstractmethod
    def name(self):
        pass


class AssociativeMergeOperator(ABC):
    @abstractmethod
    def merge(self, key, existing_value, value):
        pass

    @abstractmethod
    def name(self):
        pass


class MergeOperator(ABC):
    @abstractmethod
    def full_merge(self, key, existing_value, operand_list):
        pass

    @abstractmethod
    def partial_merge(self, key, left_operand, right_operand):
        pass

    @abstractmethod
    def name(self):
        pass


class SliceTransform(ABC):
    @abstractmethod
    def name(self):
        pass

    @abstractmethod
    def transform(self, src):
        pass

    @abstractmethod
    def in_domain(self, src):
        pass
