
from typing import *
import hashlib
import asyncio
import os
from pathlib import PurePath, Path
from contextlib import asynccontextmanager
import typing

from .workspace import TaskingDesk, tool
from .persistence import Store, JSONObject, filterObject

def compute_file_hash(path : Path):
	dig = hashlib.md5()
	buf = memoryview(bytearray(0x10000))
	with path.open("rb") as input:
		while True:
			read = input.readinto(buf)
			if read == 0:
				break
			dig.update(buf[:read])
	return dig.digest()

class Checker():
	def __init__(self, checker : 'FileDeltaChecker', store : Dict[str,JSONObject]) -> None:
		self._checker = checker
		self._store = store
		self._revisions : Dict[object,int] = dict()
		self._task : asyncio.Task | None = None
		if "id" in self._store:
			self._revisions[self._store.get("hash",None)] = cast(int,self._store["id"])
	
	async def _computeHash(self):
		raise NotImplementedError()

	async def _updateHashAndVersion(self):
		self._store["id"] = None
		await self._computeHash()
		h = self._store.get("hash",None)
		if h in self._revisions:
			self._store["id"] = self._revisions[h]

	def _refreshLater(self) -> asyncio.Task:
		"""
		Starts refreshing without waiting for the result.
		"""
		if self._task is None:
			self._task = self._checker.createTask(self._computeHash())
		return self._task
	
	async def _refresh(self):
		while True:
			task = self._refreshLater()
			if task.done():
				task.result()
				return
			await asyncio.shield(task)
			# At this point it is possible that _clear has cleared the task.
			# We must ensure we only return when a completed task is present.
	
	async def _checkVersion(self, version : int):
		await self._refresh()
		return self._revisions.get(self._store.get("hash",None), None) == version

	async def _getVersion(self):
		await self._refresh()
		h = self._store.get("hash", None)
		if h not in self._revisions:
			self._revisions[h] = self._checker._reserveVersion(self)
		return self._revisions[h]

	def _getAllVersions(self):
		return self._revisions.values()
	
	def _clear(self):
		if self._task is not None:
			self._task.cancel("Checker is being cleared.")
			self._task = None
	
	def __hash__(self):
		return id(self)
	
	def __eq__(self, value):
		return self is value

class PathChecker(Checker):
	def __init__(self, checker, store, path : Path):
		super().__init__(checker, store)
		self._subpaths = ()
		self._globCheckers : Dict[str,GlobChecker] = {}
		self._observingGlobCheckers : Set[GlobChecker] = set()
		self._path = path
		self._byteHash : bytes | None = None
	
	@override
	async def _computeHash(self):

		if not self._path.exists():
			self._subpaths = ()
			self._byteHash = None
			self._store["time"] = None
			self._store["hash"] = None
			return
		
		fmt = os.path.getmtime(self._path)
		if "hash" in self._store and self._store.get("time",None) == fmt:
			return
		
		if self._path.is_dir():

			dig = hashlib.md5(usedforsecurity=False)
			self.__subpaths = tuple(sorted(p for p in self._path.iterdir() if not self._checker._isIgnored(p)))

			for p in self.__subpaths:
				if p.is_dir():
					dig.update(b'\1')
					dig.update(p.name.encode("utf-8"))
				elif p.is_file():
					dig.update(b'\0')
					dig.update(p.name.encode("utf-8"))
				else:
					# Errors should never pass silently.
					raise Exception("Paths other than directories or files are unsupported.")
			
			self._byteHash = b'\1' + dig.digest()
			self._store["hash"] = self._byteHash.hex()
		
		elif self._path.is_file():

			self._byteHash = b'\0' + await asyncio.get_event_loop().run_in_executor(None,compute_file_hash,self._path)
			self._store["hash"] = self._byteHash.hex()
		
		else:
			raise Exception("Paths other than directories or files are unsupported.")
		
		self._store["time"] = fmt
	
	async def _getHash(self) -> bytes:
		"""
		Returns the hash code of the state of the File/Directory.
		This method may only be used when the Path is known to exist.

		It is additionally made sure that when this coroutine returns there is no clearing in progress.
		"""
		await self._refresh()
		if self._byteHash is None:
			self._byteHash = bytes.fromhex(cast(str,self._store["hash"]))
		return self._byteHash
	
	def _getGlobChecker(self, glob : str) -> GlobChecker:
		if glob not in self._globCheckers:
			if "globs" not in self._store:
				self._store["globs"] = {}
			d = cast(Dict[str,Dict[str,JSONObject]],self._store["globs"])
			if glob not in d:
				d[glob] = {}
			self._globCheckers[glob] = GlobChecker(d[glob],self,glob)
		return self._globCheckers[glob]
	
	@override
	def _clear(self):
		super()._clear()
		for g in self._observingGlobCheckers:
			g._clear()
		self._observingGlobCheckers.clear()

class GlobChecker(Checker):
	def __init__(self, store, pathChecker : PathChecker, glob : str):
		super().__init__(pathChecker._checker, store)
		self._path = pathChecker._path
		self._glob = glob
	
	@override
	async def _computeHash(self):
		
		dig = hashlib.md5(usedforsecurity=False)
		checkers = [
			self._checker._lookupCheckerByPath(p.absolute())
			for p in self._path.glob(self._glob) if not self._checker._isIgnored(p)
		]
		for c in checkers:
			c._refreshLater()

		checkers.sort(key = lambda c: c._path)
		
		for c in checkers:
			if c._path.anchor == self._path.anchor:
				dig.update(c._path.relative_to(self._path, walk_up=True).as_posix().encode())
			else:
				dig.update(c._path.as_posix().encode())
			dig.update(b'\0')
			dig.update(await c._getHash())
			c._observingGlobCheckers.add(self) # Safe to add here. See doc for _getHash.
		
		self._store["hash"] = dig.hexdigest()

class FileDeltaChecker(TaskingDesk):
	"""
	For the purposes of this documentation a "PathSet" is an absolute path
	optionally paired with a glob pattern.

	The state of a PathSet is defined the following way:
	- For a Path that does not exist, an unspecified special state.
	- For a Path pointing to a file, the content of the file.
	- For a Path pointing to a directory, the list of file and subdirectory names.
	- For a Path & glob pattern pair, the combination of the state of all live paths matched by the pattern.

	Regardless of which one applies, several special paths are excluded from all states. (Notably __pycache__ paths.)

	FileDeltaChecker associates with each absolute PathSet's each observed state a unique version number.
	The version number can be queried using the *query* method. A version number is considered live
	if the corresponding PathSet's state is paired with the version number.

	The live-ness of a version number can be queried using the *test* method.

	The FileDeltaChecker object caches all queries. Changes to a PathSet's state after it has
	already been queried may or may not be visible.
	"""
	
	__ignored = [
		"__pycache__",
		".git"
	]

	def __init__(self, data : Dict[str,JSONObject]):
		self.__finalizing = False
		self.__checkers : Dict[Path,PathChecker] = dict()
		self.__checkersByVersion : Dict[int,Checker] = dict()
		self.__data = data

		if "items" not in self.__data:
			self.__data["items"] = {}
		
		self.__items : Dict[str,Dict[str,JSONObject]] = cast(Dict[str,Dict[str,JSONObject]],self.__data["items"])

		for (k,v) in self.__items.items():
			pc = None
			if "id" in v or "globs" in v:
				pc = self._lookupCheckerByPath(Path(k))
				for v in pc._getAllVersions():
					self.__checkersByVersion[v] = pc
				for (g,d) in cast(Dict[str,Dict[str,JSONObject]],v.get("globs",{})).items():
					if "id" in d:
						gc = pc._getGlobChecker(g)
						for v in gc._getAllVersions():
							self.__checkersByVersion[v] = gc
	
	@classmethod
	@asynccontextmanager
	async def setup(cls) -> AsyncGenerator[Self]:
		async with Store.init() as store:
			data = store[__file__]
			val = cls(data)
			try:
				yield val
			finally:
				val.__finalizing = True
				filterObject(data, lambda _, v: v in [{},None])

	def _isIgnored(self, path : Path):
		return any(i in path.parts for i in FileDeltaChecker.__ignored)

	def _reserveVersion(self, ch : Checker):
		v = cast(int,self.__data.get("counter",0))
		self.__data["counter"] = v + 1
		self.__checkersByVersion[v] = ch
		return v

	def _lookupCheckerByPath(self, path : Path):
		pco = self.__checkers.get(path,None)
		if pco is None:
			key = str(path)
			store = self.__items.get(key, None)
			if store is None:
				self.__items[key] = store = dict()
			self.__checkers[path] = pco = PathChecker(self,store,path)
		return pco
	
	def _lookupCheckerByPathAndGlob(self, path : Path, glob : str):
		return self._lookupCheckerByPath(path)._getGlobChecker(glob)
	
	@tool
	async def query(self, path: Path, glob : str | ellipsis = ...):
		assert not self.__finalizing
		path = Path(path).absolute()
		if glob is ...:
			checker = self._lookupCheckerByPath(path)
		else:
			checker = self._lookupCheckerByPathAndGlob(path, glob)
		return await checker._getVersion()
	
	@tool
	async def test(self, version : int):
		assert not self.__finalizing
		c = self.__checkersByVersion.get(version,None)
		return c is not None and await c._checkVersion(version)
	
	@tool
	def clear(self, path : Path, recursive : bool = False):
		"""
		Signals to the delta checker that the state of the path has been modified.
		"""

		assert not self.__finalizing

		# Normally this function shouldn't be needed.
		# We should not be querying a path before we create or modify them.
		# But I anticipate it could happen.

		path = Path(path).absolute()
		if recursive:
			for (p,i) in self.__checkers.items():
				if p.is_relative_to(path):
					i._clear()
		else:
			pco = self.__checkers.get(path,None)
			if pco is not None:
				pco._clear()
