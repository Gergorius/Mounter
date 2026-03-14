
from typing import *
from warnings import deprecated
from contextvars import Context, ContextVar
from functools import wraps
from inspect import BoundArguments, Signature, signature
import asyncio

A = TypeVar("A")
B = TypeVar("B")
C = TypeVar("C")
D = TypeVar("D")
Z = TypeVar("Z")
P = ParamSpec("P")
T = TypeVar("T")
G = TypeVarTuple("G")

_IS_CURRENT_HELPER : ContextVar[None] = ContextVar("_IS_CURRENT_CONTEXT_HELPER")
def isCurrentContext(c : Context):
	with _IS_CURRENT_HELPER.set(None):
		return _IS_CURRENT_HELPER in c

@deprecated("Currently unused and may be subject to removal")
class compose(Generic[A,Z]):
	__functions : Tuple
	
	if TYPE_CHECKING:
		@overload # type: ignore
		def __new__(cls, a : Callable[[A],Z]) -> Callable[[A],Z]: ... # type: ignore
		@overload
		def __new__(cls, a : Callable[[B],Z], b : Callable[[A],B]) -> Callable[[A],Z]: ... # type: ignore
		@overload
		def __new__(cls, a : Callable[[C],Z], b : Callable[[B],C], c : Callable[[A],B]) -> Callable[[A],Z]: ... # type: ignore
		@overload
		def __new__(cls, a : Callable[[D],Z], b : Callable[[C],D], c : Callable[[B],C], d : Callable[[A],B]) -> Callable[[A],Z]: ... # type: ignore

	@overload
	def __new__(cls, *arg):
		l = []
		for f in arg:
			if type(f) == compose:
				l.extend(f.__functions)
		if len(l) == 1: return l[0]
		x = super().__new__(cls)
		x.__functions = arg
		return x

	def __call__(self, x : A) -> Z:
		for f in reversed(self.__functions):
			x = f(x)
		return cast(Z,x)
	
	def __hash__(self):
		return hash(self.__functions)
	
	def __eq__(self, value):
		if isinstance(value,compose):
			return self.__functions == value.__functions
	
	def __str__(self):
		return f"compose{str(self.__functions)}"
	
	def __repr__(self):
		return f"compose{repr(self.__functions)}"

def makeKey(bound : BoundArguments):
	return tuple(bound.args) + (frozenset(bound.kwargs.items()),)

class once(Generic[P,T]):
	"""
	Caches all calls to the decorated function. Repeated calls with
	the same set of arguments will return the result of the previous call.

	Note that unlike Python's `functools.cache`, this saves ALL calls and is
	intended for functions with side-effects where avoiding repeated calls is desired.
	"""
	def __init__(self, fun: Callable[P,T]):
		self.__fun : Callable[P,T] = fun
		self.__name : str | None = None
		self.__table : Dict[Tuple,T] | None = None
		self.__sig : Signature | None = None
	
	def __set_name__(self, cls, name : str):
		self.__name = name
		fun_set_name = getattr(self.__fun,"__set_name__", None)
		if fun_set_name is not None:
			fun_set_name(cls,name)
	
	def __get__(self, obj, type : Type):
		if obj is None:
			return self
		bound = once(self.__fun.__get__(obj, type))
		setattr(obj, cast(str,self.__name), bound)
		return bound
	
	def __call__(self, *args : P.args, **kwargs : P.kwargs) -> T:
		if self.__table is None:
			self.__table = dict()
			self.__sig = signature(self.__fun)
		
		boundArgs = cast(Signature,self.__sig).bind(*args, **kwargs)
		boundArgs.apply_defaults()
		key = makeKey(boundArgs)
		if key not in self.__table:
			self.__table[key] = self.__fun(*args, **kwargs)
		return self.__table[key]

@deprecated("Currently unused and may be subject to removal")
class event(Generic[P]):
	__handlers : List[Callable[P,bool | None]] | None
	def __init__(self):
		super().__init__()
		self.__handlers = None
	
	def __set_name__(self, _, name : str):
		self.__name = name
	
	def __get__(self, obj, type : Type):
		if obj is None:
			return self
		bound : event[P] = event()
		setattr(obj, self.__name, bound)
		return bound

	def __iadd__(self, arg : Callable[P,bool | None]):
		if self.__handlers is None:
			self.__handlers = []
		self.__handlers.append(arg)
		return self
	
	def __isub__(self, arg : Callable[P,bool | None]):
		if self.__handlers is not None:
			self.__handlers.remove(arg)
		return self
	
	def __call__(self, *args : P.args, **kwargs : P.kwargs):
		hl = self.__handlers
		if hl is None:
			return
		i = 0
		while i < len(hl):
			r = hl[i](*args,**kwargs)
			if r is False:
				hl.pop(i)
			else:
				i += 1

class singleton(Generic[T]):
	"""
	On accessing the decorated method: It is called and then subsequently replaced with the result.
	"""
	def __init__(self, fun : Callable[[],T]):
		self.__fun = fun
	
	def __set_name__(self, owner, name : str):
		self.__owner = owner
		self.__name = name
		sn = getattr(self.__fun,"__set_name__",None)
		if sn is not None:
			sn(owner, name)
	
	def __get__(self, obj, owner) -> T:
		res = self.__fun()
		setattr(self.__owner, self.__name, res)
		return res

class AsyncStream(Generic[A]):
	class __Iterable(AsyncIterable):
		def __init__(self, outer : AsyncStream[A]):
			self.__outer = outer
		
		def __aiter__(self):
			return self.__outer.__iterate()
	
	def __init__(self) -> None:
		super().__init__()
		self.__next : asyncio.Event | None = asyncio.Event()
		self.__items : List[A] = []
		self.__iterable : AsyncIterable[A] = self.__Iterable(self)
	
	def extend(self, items : Iterable[A]):
		assert self.__next is not None
		self.__items.extend(items)
		self.__next.set()
	
	def append(self, *items : A):
		self.extend(items)
	
	def close(self):
		x = self.__next
		self.__next = None
		cast(asyncio.Event,x).set()
	
	def isClosed(self):
		return self.__next is None
	
	def items(self):
		return self.__iterable
	
	async def __iterate(self):
		i = 0
		while True:
			if i == len(self.__items):
				if self.__next is None:
					return
				self.__next.clear()
				await self.__next.wait()
			else:
				yield self.__items[i]
				i += 1
