
from typing import *
from contextlib import asynccontextmanager
from pathlib import Path
import asyncio

from .exceptions import MounterException
from .workspace import Desk, tool
from .delta import FileDeltaChecker
from .persistence import JSONObject, Store

class ConflictingReservationException(MounterException):
	def __init__(self, path : Path):
		super().__init__()
		self.__path = path

class PathLock(Desk):
	def __init__(self, data : Dict[str,Dict[str,Dict[str,JSONObject]]]):
		self.__data = data
		self.__locked : Dict[str,str | ellipsis] = {}
	
	@classmethod
	@asynccontextmanager
	async def setup(cls) -> AsyncGenerator[Self]:
		async with(
			Store.init() as store,
			FileDeltaChecker.init()):
			pl = cls(store)
			try:
				yield pl
			finally:
				pl.__finalize()
	
	@overload
	@tool
	def reserve(self,p : Path) -> None: ...
	@overload
	@tool
	def reserve(self,p : Path,key : str) -> Dict[str,JSONObject]: ...
	
	@tool
	def reserve(self,p : Path,key : str | ellipsis = ...) -> Dict[str,JSONObject] | None:
		"""
		Reserves the specified path and returns a persisted storage associated with it.
		If the key does not match the key of the previous reservation, the storage is cleared first.

		Over the lifetime of the PathTracker, each path may only be reserved once.
		"""
		p = Path(p).resolve()
		s = p.as_posix()
		if s in self.__locked:
			raise ConflictingReservationException(p)
		self.__locked[s] = key
		if key is ...:
			return None
		if key not in self.__data:
			self.__data[key] = {}
		keySpecificData = self.__data[key]
		if s not in keySpecificData:
			keySpecificData[s] = {}
		return keySpecificData[s]
	
	@tool
	async def copy(self,source : Path,target : Path):
		x = cast(Dict[str,JSONObject],self.reserve(target,__file__))
		v = await FileDeltaChecker.query(source)
		if x.get("v",None) != v or not target.exists():
			x.pop("v",None)
			await asyncio.get_running_loop().run_in_executor(None, source.copy, target)
			x["v"] = v
			FileDeltaChecker.clear(target, recursive = source.is_dir())
		return target

	def __finalize(self):
		for (key,ksd) in self.__data.items():
			for k in [path for path in ksd.keys() if self.__locked.get(path,None) != key]:
				del ksd[k]
		
		for key in [key for key, ksd in self.__data.items() if len(ksd) == 0]:
			del self.__data[key]