
from typing import Iterable, List, Tuple, Dict, Set, Generator
from contextlib import asynccontextmanager, nullcontext
import asyncio
import multiprocessing

from .workspace import Desk, tool

class SubprocessManager(Desk):
	def __init__(self):
		self.__semaphore = asyncio.Semaphore(max(1,multiprocessing.cpu_count()))
	
	@asynccontextmanager
	async def setup():
		yield SubprocessManager()

	@tool
	@asynccontextmanager
	async def startSubprocess(self, program, *args, **kwargs):
		"""
		Returns an async context manager which, when entered starts the specified
		program with the given args as if by asyncio.create_subprocess_exec.

		This will block if starting the subprocess would exceed the process limit.

		Exiting the context manager sends a terminate to the process and waits for
		it to finish.
		"""
		async with self.__semaphore:
			sp = await asyncio.create_subprocess_exec(program, *args, **kwargs)
			try:
				yield sp
			finally:
				if sp.returncode is None:
					sp.terminate()
					await sp.wait()
