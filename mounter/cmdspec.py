
from typing import *
from itertools import *
from enum import Enum
from abc import abstractmethod, ABC
from .misc import singleton

A = TypeVar('A')
B = TypeVar('B')
T = TypeVarTuple('T')

class CmdSpec(ABC):
	"""
	A cmd spec is a class of helper objects for building console commands.
	"""
	@singleton
	def EMPTY():
		"""
		The empty cmd spec. It cannot be combined with anything other than itself.
		"""
		return Struct()

	@abstractmethod
	def deconstruct(self) -> Generator[CmdSpec, CmdSpec | None, CmdSpec]: ...

	def generate(self):
		for k in self.deconstruct():
			yield from k.generate()

	def isEmpty(self):
		for _ in self.generate():
			return False
		return True

	@abstractmethod
	def _shallowEq(l : Self, r : Self): ...
	
	def _eph(self,*live : Self):
		"""
		Returns the first argument that is shallow-equal to self. If none are, returns self.
		"""
		for r in live:
			if type(self) == type(r) and self._shallowEq(r):
				return r
		return self
	
	@abstractmethod
	def __eq__(l, r): ...

	@abstractmethod
	def __hash__(self): ...

	@abstractmethod
	def __add__(l : CmdSpec,r : CmdSpec) -> CmdSpec: ...

	def replace(self, old : CmdSpec, new : CmdSpec):
		"""
		Replaces all subtrees equal to the first argument with the second.
		"""
		if old == self:
			return new
		gen = self.deconstruct()
		try:
			sv = None
			while True:
				sv = gen.send(sv).replace(old,new)
		except StopIteration as si:
			return cast(CmdSpec,si.value)

class Unit(CmdSpec):
	__value : Any
	def __new__(cls, value : Any):
		self = super().__new__(cls)
		self.__value = value
		return self
	
	@override
	def __add__(left, right):
		assert isinstance(right, Unit)
		if left.__value != right.__value:
			raise Exception(f"Attempt to combine Unit CommandSpecs, but the values are distinct: {left.__value} != {right.__value}")
		else:
			return left
	
	def _shallowEq(l : Self, r : Self):
		return l.__value is r.__value
	
	def deconstruct(self):
		yield from ()
		return self
	
	def getValue(self):
		return self.__value
	
	@override
	def generate(self):
		return (self.__value,)
	
	def __eq__(l, r):
		return l is r or isinstance(r,Unit) and l.__value == r.__value
	
	def __hash__(self):
		return hash(self.__value)
	
class Struct(CmdSpec):
	@singleton
	def _empty():
		self = super().__new__(Struct)
		self.__members = ()
		return self

	__members : Tuple[CmdSpec,...]
	def __new__(cls, *members : Iterable[CmdSpec] | CmdSpec):
		mt = tuple(k for c in members for k in ([c] if isinstance(c,CmdSpec) else c))
		if mt == ():
			return Struct._empty
		self = super().__new__(cls)
		self.__members = mt
		return self
	
	def deconstruct(self : Struct) -> Generator[CmdSpec, CmdSpec | None, CmdSpec]:
		li = None
		for c0 in self.__members:
			c1 = yield c0
			if c1 is not None:
				if li is None:
					li = []
				li.append(c1)
		return Struct._empty if li is None else Struct(li)._eph(self)
	
	def _shallowEq(l : Self, r : Self):
		return len(l.__members) == len(r.__members) and all(a is b for a,b in zip(l.__members,r.__members))

	@override
	def __add__(l, r):
		assert isinstance(r, Struct)
		if l is r: return l
		s = Struct(a + b for a,b in zip(l.__members,r.__members,strict=True))
		return s._eph(l,r)
	
	def __eq__(l, r):
		return l is r or isinstance(r,Struct) and l.__members == r.__members
	
	def __hash__(self):
		return hash(self.__members)

def units(*vals : Any):
	return Struct(Unit(k) for k in vals)

class Series(CmdSpec):
	__members : Tuple[CmdSpec,...]

	@singleton
	def _empty():
		self = super().__new__(Series)
		self.__members = ()
		return self
	
	def __new__(cls, *members : Iterable[CmdSpec] | CmdSpec):
		mt = tuple(k for c in members for k in ([c] if isinstance(c,CmdSpec) else c))
		if mt == ():
			return Series._empty

		self = super().__new__(cls)
		self.__members = mt
		return self
	
	def deconstruct(self):
		li = None
		for c0 in self.__members:
			c1 = yield c0
			if c1 is not None:
				if li is None:
					li = []
				li.append(c1)
		return Series._empty if li is None else Series(li)._eph(self)
	
	def _shallowEq(l : Self, r : Self):
		return len(l.__members) == len(r.__members) and all(a is b for a,b in zip(l.__members,r.__members))
	
	def __add__(l, r):
		assert isinstance(r, Series)
		if r.__members == ():
			return l
		if l.__members == ():
			return r
		
		x,y = l.__members[-1],r.__members[0]		
		z = x + y

		if len(l.__members) != 1 and len(r.__members) != 1 and z.isEmpty():
			return Series((*l.__members[:-1], *r.__members[1:]))._eph(l,r)
		else:
			return Series((*l.__members[:-1], z, *r.__members[1:]))._eph(l,r)
	
	def __eq__(l, r):
		return isinstance(r,Series) and l.__members == r.__members
	
	def __hash__(self):
		return hash(self.__members)

class Group(CmdSpec):
	__data : Dict[Any,CmdSpec]

	@singleton
	def _empty():
		self = super().__new__(Group)
		self.__data = {}
		return self

	def __new__(cls, members : Dict[Any,CmdSpec] | None = None):
		if members is None:
			return Group._empty
		members = dict(members)
		if members == {}:
			return Group._empty
		
		self =  super().__new__(cls)
		self.__data = members
		return self
	
	def _shallowEq(l : Self, r : Self):
		# Ordering of keys must be the same.
		return(
			len(l.__data) == len(r.__data) and
			all((k0 == k1 and v0 is v1) for (k0,v0),(k1,v1) in zip(l.__data.items(),r.__data.items()))
		)
	
	def deconstruct(self):
		di = None
		for k,v0 in self.__data.items():
			v1 = yield v0
			if v1 is not None:
				if di is None:
					di = {}
				di[k] = v1
		return Group._empty if di is None else Group(di)._eph(self)
	
	def __add__(l, r):
		assert isinstance(r, Group)
		if l is r: return l
		d = dict(l.__data)
		for k,y in r.__data.items():
			x = d.get(k)
			d[k] = y if x is None else x + y
		return Group(d)._eph(l,r)
	
	def __eq__(l, r):
		return isinstance(r,Group) and l.__data == r.__data

	def __hash__(self):
		return hash(frozenset(self.__data.items()))


