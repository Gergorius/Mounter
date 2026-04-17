
from typing import *
from abc import ABC, abstractmethod
from .misc import singleton, once
from .exceptions import MounterException

class Addable(Protocol):
	def __add__(l : Self,r : Self) -> Self: ...

class IAddable(ABC):
	@abstractmethod
	def __add__(l : Self,r : Self) -> Self: ...

	@property
	@abstractmethod
	def idempotent(self) -> bool:
		"""
		Should be True if the + operator is idempotent over this object. That is, x + x == x.
		"""

T = TypeVar('T', covariant=True)
K = TypeVar('K', contravariant=True)
V = TypeVar('V', covariant=True, bound=Addable)

class MTree(IAddable, Generic[T], Iterable[T]):
	"""
	`MTree` is a class of immutable data structures that have specialised behaviours for addition.
	The behaviour depends on the structure.
	"""

	@abstractmethod
	def __iter__(self) -> Iterator[T]: ...
	
	@abstractmethod
	def __eq__(l, r): ...

	@abstractmethod
	def __hash__(self): ...

def isIdempotent(value : Addable) -> bool:
	if isinstance(value,IAddable):
		return value.idempotent
	else:
		return value + value == value

class ConstMismatchException(MounterException):
	pass

class Const(Generic[T], MTree[T]):
	"""
	An `MTree` consisting of a series of values. Addition verifies that two instances
	are equal and returns either. Addition will raise an exception on attempting to add
	two non-equal instances.
	"""
	__data : Tuple[T,...]

	@singleton
	def _empty(cls : Type[Const]):
		self = super().__new__(cls)
		self.__data = ()
		return self

	def __new__(cls, *values):
		if len(values) == 0:
			return Const._empty
		self = super().__new__(cls)
		self.__data = tuple(values)
		return self
	
	def __add__(l, r : Self):
		if not isinstance(r,Const): return NotImplemented
		if l.__data is not r.__data and l.__data != r.__data:
			raise ConstMismatchException(f"Attempt to add Consts with distinct values: {l.__data} != {r.__data}")
		return l
	
	@property
	def data(self): return self.__data
	
	@property
	def idempotent(self): return True
	
	def __iter__(self):
		return iter(self.__data)
	
	def __len__(self):
		return len(self.__data)
	
	def __getitem__(self, key):
		return self.__data[key]
	
	def __hash__(self):
		return hash(self.__data)
	
	def __eq__(l, r):
		return l is r or type(l) == type(r) and l.__data == r.__data

class Vector(Generic[V], MTree[V]):
	"""
	An `MTree` representing a series of addable values. Adding two such instances
	adds the corresponding inner values pairwise, like adding vectors. The length of the two
	vectors must match.
	"""
	__data : Tuple[V,...]
	__idempotent : bool | None = None

	@singleton
	def _empty(cls : Type[Vector]):
		self = super().__new__(cls)
		self.__data = ()
		self.__idempotent = True
		return self

	def __new__(cls, elems : Iterable[V]):
		elems = tuple(elems)
		if len(elems) == 0: return Vector._empty
		self = super().__new__(cls)
		self.__data = elems
		return self
	
	@property
	def data(self):
		return self.__data
	
	@property
	def idempotent(self):
		if self.__idempotent is None:
			self.__idempotent = all(isIdempotent(v) for v in self.__data)
		return self.__idempotent
	
	def __iter__(self):
		return iter(self.__data)
	
	def __len__(self):
		return len(self.__data)
	
	def __getitem__(self, key):
		return self.__data[key]
	
	def __add__(l, r : Vector[V]) -> Vector[V]:
		if not isinstance(r,Vector): return NotImplemented
		if l is r and l.idempotent: return l
		return Vector(x + y for x,y in zip(l.__data,r.__data,strict=True))
	
	def __eq__(l, r):
		return l is r or type(l) == type(r) and l.__data == r.__data
	
	def __hash__(self):
		return hash(self.__data)

class Group(Generic[K,V],MTree[V]):
	"""
	An `MTree` consisting of ordered key-value pairs. The values must be addable.
	
	When adding two groups, the dictionary union is taken. If a key is present in both groups,
	the corresponding values are summed.
	"""
	__data : Dict[K,V]
	__idempotent : bool | None = None

	@singleton
	def _empty(cls : Type[Group]):
		self = super().__new__(cls)
		self.__data = dict()
		self.__idempotent = True
		return self
	
	@overload
	def __new__(cls) -> Group[K,V]: ...

	@overload
	def __new__(cls, data : Dict[K,V]) -> Group[K,V]: ...

	def __new__(cls, data : Dict[K,V] | None = None) -> Group[K,V]:
		if data is None: return Group._empty
		data = dict(data)
		if len(data) == 0: return Group._empty
		self = super().__new__(cls)
		self.__data = dict(data)
		return self
	
	def __iter__(self):
		return iter(self.__data.values())
	
	def __len__(self):
		return len(self.__data)
	
	@property
	def keys(self):
		yield from self.__data.keys()

	@property
	def idempotent(self):
		if self.__idempotent is None:
			self.__idempotent = all(isIdempotent(v) for v in self.__data.values())
		return self.__idempotent
	
	def __getitem__(self, key):
		return self.__data[key]
	
	def __add__(l, r : Group[K,V]):
		if not isinstance(r,Group): return NotImplemented
		d = dict(l.__data)
		for k,v in r.__data.items():
			if k in d:
				d[k] += v
			else:
				d[k] = v
		return Group(d)
	
	def __eq__(l, r):
		return l is r or type(l) == type(r) and len(l.__data) == len(r.__data) and all(x == y for x,y in zip(l.__data.items(),r.__data.items()))
	
	def __hash__(self):
		return hash(tuple(self.__data.items()))
