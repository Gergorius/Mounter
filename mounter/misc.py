
from typing import TypeVar, ParamSpec, Dict, Tuple, Callable, Generic, List
from contextvars import Context, ContextVar
from inspect import BoundArguments, signature

A = TypeVar("A")
P = ParamSpec("P")
T = TypeVar("T")

_IS_CURRENT_HELPER = ContextVar("_IS_CURRENT_CONTEXT_HELPER")
def is_current_context(c : Context):
	with _IS_CURRENT_HELPER.set(None):
		return _IS_CURRENT_HELPER in c

def make_key(bound : BoundArguments):
	return tuple(bound.args) + (frozenset(bound.kwargs.items()),)

class once(Generic[P,T]):
	"""
	Caches all calls to the decorated function. Repeated calls with
	the same set of arguments will return the result of the previous call.

	Note that unlike Python's `functools.cache`, this saves ALL calls and is
	intended for functions with side-effects where avoiding repeated calls is desired.
	"""
	def __init__(self, fun: Callable[P,T]):
		self.__fun = fun
		self.__name = None
		self.__table = None
		self.__sig = None
	
	def __set_name__(self, _, name):
		self.__name = name
	
	def __get__(self, obj, type):
		if obj is None:
			return self
		bound = once(self.__fun.__get__(obj, type))
		setattr(obj, self.__name, bound)
		return bound
	
	def __call__(self, *args, **kwargs) -> T:
		if self.__table is None:
			self.__table : Dict[Tuple,T] = {}
			self.__sig = signature(self.__fun)
		
		boundArgs = self.__sig.bind(*args, **kwargs)
		boundArgs.apply_defaults()
		key = make_key(boundArgs)
		if key not in self.__table:
			self.__table[key] = self.__fun(*args, **kwargs)
		return self.__table[key]

class event(Generic[P]):
	def __init__(self):
		self.__handlers : List[Callable[P,bool | None]] = None
	
	def __set_name__(self, _, name):
		self.__name = name
	
	def __get__(self, obj, type):
		if obj is None:
			return self
		bound = event()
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
