
from .params import OBJECT_PATH
from typing import Dict, List, Tuple, Callable
from contextvars import ContextVar
from contextlib import asynccontextmanager
from .workspace import Desk, tool
from pathlib import Path
from time import time

import json

PERSIST_PATH = ContextVar("PERSIST_PATH")

JSONObject = str | int | float | Dict[str,'JSONObject'] | List['JSONObject'] | bool | None

class Store(Desk):
	def __init__(self, data : Dict[str,Dict[str,JSONObject]]):
		self.__data = data
	
	@asynccontextmanager
	async def setup():
		file = PERSIST_PATH.get(default=None)
		if file is None:
			file = OBJECT_PATH.get().joinpath("persist.json")
		
		data = None
		if file.exists():
			with file.open("rt", encoding="utf-8") as i:
				data : JSONObject = json.load(i) # Prefer lossless.
			
			assert isinstance(data,dict), f"{file}: Expected a JSON dictionary."

			oldestAllowedTime = time() - 60 * 60 * 24 * 30
			if data[__file__]["created"] < oldestAllowedTime:
				data = None
		
		if data is None:
			data : Dict[str, Dict[str,JSONObject]] = {__file__:{"created": time()}}
		
		try:
			yield Store(data)
		finally:
			for k in tuple(k for (k,v) in data.items() if len(v) == 0):
				del data[k]
			
			data[__file__]["modified"] = time()

			file.parent.mkdir(exist_ok=True,parents=True)

			with file.open("wt", encoding="utf-8") as o:
				o.write(json.dumps(data,ensure_ascii = False,sort_keys = True,indent="\t", allow_nan=False))
	
	@tool
	def __getitem__(self, key : str) -> Dict[str,JSONObject]:
		val = self.__data.get(key,default=None)
		if val is None:
			self.__data[key] = val = {}
		return val

def filterObject(d : JSONObject, f : Callable[[JSONObject],bool]):
	"""
	Recursively removes all object fields from the given JSONObject that match the given predicate.
	"""
	if isinstance(d,List | Tuple):
		for v in d:
			filterObject(v,f)
	if isinstance(d,Dict):
		for v in d.values():
			filterObject(v, f)
		for k in [k for (k,v) in d.items() if f(v)]:
			del d[k]
