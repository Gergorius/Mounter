
from typing import *
from functools import wraps, partial
from contextvars import ContextVar
from contextlib import asynccontextmanager, nullcontext
from asyncio import TaskGroup, EventLoop
from enum import Enum
import asyncio

from .exceptions import MounterException

A = TypeVar("A")
P = ParamSpec("P")
D = TypeVar("D", bound='Desk')

class _DeskState(Enum):
	DEFAULT : _DeskState
	INITING : _DeskState
	EXITING : _DeskState

class _DeskType(Protocol[P,D]):
	_desk : ClassVar[ContextVar[D | _DeskState] | None]
	@classmethod
	def setup(cls, *args : P.args, **kwargs : P.kwargs) -> AsyncContextManager[D]: ...

class Desk:
	_desk : ClassVar[ContextVar[Self | _DeskState] | None] = None

	def __init_subclass__(cls):
		super().__init_subclass__()
		if "_desk" not in cls.__dict__:
			cls._desk = ContextVar(f"{cls.__name__} desk", _DeskState.DEFAULT)
	
	@classmethod
	@asynccontextmanager
	async def setup(cls) -> AsyncGenerator[Self]:
		"""
		Returns an asynchronous context manager that produces an instance of this class.

		Do not call this directly. Use the init method instead.
		"""
		yield cls()
	
	@classmethod
	@asynccontextmanager
	async def init(cls : Type[_DeskType[P,D]], *args : P.args, **kwargs : P.kwargs) -> AsyncGenerator[D]:
		cv = cls._desk
		assert cv is not None
		v = cv.get()
		if _DeskState.DEFAULT == v:
			cv.set(_DeskState.INITING)
			async with cls.setup(*args,**kwargs) as result:
				cv.set(result)
				try:
					yield result
				finally:
					cv.set(_DeskState.EXITING)
		elif _DeskState.INITING == v:
			raise Exception("Desk is currently initializing.")
		elif _DeskState.EXITING == v:
			raise Exception("Desk is currently exiting.")
		else:
			assert len(args) + len(kwargs) == 0, "Only the first init call is allowed to specify arguments."
			try:
				yield cast(D,v)
			finally:
				assert cv.get() is v, "Context was concurrently cleared."
	
	@classmethod
	def get(cls):
		d = cls._desk.get()
		assert not isinstance(d,_DeskState), "Must be inside desk context"
		return d
	
	@classmethod
	def isEntered(cls):
		return _DeskState.DEFAULT != cls._desk.get()

class tool(Generic[D,P,A]):
	"""
	Decorator for a function in a desk class.
	Invoking on the class is equivalent to invoking on the desk instance.
	"""
	def __init__(self, value : Callable[Concatenate[D,P],A]):
		self.__value = value
	
	def __set_name__(self, owner : Type[D], name):
		self.__owner = owner
		self.__name = name
		v = getattr(self.__value,"__set_name__",None)
		if v is not None:
			v(owner,name)
	
	@overload
	def __get__(self, obj : None, type : Type[D]) -> Self: ...
	@overload
	def __get__(self, obj : D, type : Type[D]) -> Callable[P,A]: ...

	def __get__(self, obj : D | None, type : Type[D]) -> Callable[P,A]:
		if obj is None:
			return self
		vd = getattr(self.__value,"__get__",None)
		if vd is not None:
			return vd(obj,type)
		return partial(self.__value,obj)
	
	@property
	def __call__(self):
		return getattr(self.__owner.get(),self.__name)

class TaskingDesk(Desk):
	"""
	A desk with a `TaskGroup` or `EventLoop` associated with it.

	Allthough `TaskingDesk` can be used like any other `Desk`, it is highly recommended
	to derive from it.
	"""

	def __init__(self, taskGroup : TaskGroup | EventLoop):
		super().__init__()
		self.__taskGroup = taskGroup
	
	@classmethod
	@asynccontextmanager
	async def setup(cls) -> AsyncGenerator[Self]:
		async with TaskGroup() as group:
			yield cls(group)
	
	@tool
	def createTask(self, coro : Coroutine[Awaitable,None,A]):
		return self.__taskGroup.create_task(coro)

T = TypeVar("T", bound=TaskingDesk)

def wstask(fun : Callable[Concatenate[T,P],Coroutine[Awaitable,None,A]]) -> Callable[Concatenate[T,P],Awaitable[A]]:
	"""
	This is a decorator that creates shielded tasks using `self`'s (which is expected
	to be of type `TaskingDesk`) createTask function.
	"""
	@wraps(fun)
	def wrapper(self : T, *args : P.args, **kwargs : P.kwargs):
		return asyncio.shield(self.createTask(fun(self,*args,**kwargs)))
	return wrapper
