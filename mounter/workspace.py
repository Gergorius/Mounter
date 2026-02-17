
from typing import Generic, Type, TypeVar, List, ParamSpec, Callable, AsyncContextManager, Coroutine, Self, Concatenate
from functools import wraps
from contextvars import ContextVar
from contextlib import AsyncExitStack
from asyncio import current_task, TaskGroup
import asyncio

from .exceptions import MounterException

P = ParamSpec("P")
T = TypeVar("T")

_WORKSPACE : ContextVar[Workspace] = ContextVar("Workspace")

class _WorkspaceExitStack(AsyncExitStack):
	def pop_all(self):
		raise Exception("pop_all is disabled.")

class Workspace(AsyncContextManager):
	def __init__(self):
		self.__exitStack = _WorkspaceExitStack()
		self.__taskGroup = TaskGroup()
		self.__isExiting = False
	
	async def __aenter__(self):
		if _WORKSPACE.get(default=None) is not None:
			raise MounterException("Already in a workspace.")
		self.__task = current_task()
		await self.__taskGroup.__aenter__()
		self.__exitStack.enter_context(_WORKSPACE.set(self))
		return self
	
	async def __aexit__(self, *args, **kwargs):
		self.__isExiting = True
		self.__exitStack.push_async_exit(self.__taskGroup)
		return await self.__exitStack.__aexit__(*args, **kwargs)
	
	def isInMainTask(self):
		return current_task() is self.__task
	
	def getExitStack(self) -> AsyncExitStack:
		assert self.isInMainTask(), "Exit stack should only be used in the task that spawned it."
		return self.__exitStack
	
	def getTaskGroup(self):
		"""
		Returns the top level task group of the workspace.
		This task group will be the first to be closed in the context stack.
		"""
		return self.__taskGroup
	
	def isExiting(self):
		return self.__isExiting

def getWorkspace():
	"""
	Returns the active workspace instance.
	"""
	return _WORKSPACE.get()

class Desk(Generic[P]):
	def __init_subclass__(cls):
		cls.__desk : ContextVar[List[Self]] = ContextVar(f"{cls.__name__} desk")
	
	def setup(*args : P.args, **kwargs : P.kwargs) -> AsyncContextManager[Self]:
		"""
		This should return an asynchronous context manager which yields
		an instance of the class.
		"""
		raise NotImplementedError()

	@classmethod
	async def init(cls, *args : P.args, **kwargs : P.kwargs) -> Self:
		ws = getWorkspace()
		assert not ws.isExiting() and ws.isInMainTask()
		l : List[Self] | None = cls.__desk.get(default=None)
		if l is None:
			stack = ws.getExitStack()
			l = []
			stack.enter_context(cls.__desk.set(l))

			context_manager : AsyncContextManager[Self] = cls.setup(*args, **kwargs)
			x = await stack.enter_async_context(context_manager)

			l.append(x)
			stack.callback(l.clear)
		else:
			assert len(args) + len(kwargs) == 0, "Cannot call init with arguments after it was already initialized."
			x, = l
		
		return x
	
	@classmethod
	def get(cls):
		x, = cls.__desk.get()
		return x

def wstask(fun : Callable[P,Coroutine[None,None,T]]) -> Callable[P,asyncio.Future[T]]:
	"""
	This is a decorator that converts coroutines into shielded tasks running in the
	active workspace's top level task group.
	"""
	@wraps(fun)
	def wrapper(*args : P.args, **kwargs : P.kwargs):
		return asyncio.shield(getWorkspace().getTaskGroup().create_task(fun(*args,**kwargs)))
	return wrapper

A = TypeVar("A", bound=Desk)

class tool(Generic[A,P,T]):
	"""
	Decorator for a function in a desk class.
	Invoking on the class is equivalent to invoking on the desk instance.
	"""
	def __init__(self, value : Callable[Concatenate[A,P],T]):
		self.__value = value
	
	def __set_name__(self, owner, name):
		self.__name = name
		v = getattr(self.__value,"__set_name__",None)
		if v is not None:
			v(owner,name)
	
	def __get__(self, obj : A | None, type : Type[A]) -> Callable[P,T]:
		if obj is None:
			# Allow subclasses to override.
			return getattr(type.get(),self.__name)
		else:
			# Allow value's descriptor protocol to take effect.
			return self.__value.__get__(obj, type)

