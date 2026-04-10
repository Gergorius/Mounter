
from typing import *
from contextlib import asynccontextmanager, nullcontext
import asyncio
import multiprocessing
from os import PathLike

from .mtree import MTree, Const
from .workspace import Desk, tool

CmdSpec = MTree['CmdSpec' | str | bytes | PathLike]

def resolveCMDSpec(p : CmdSpec) -> Generator[str | bytes | PathLike]:
	for v in p:
		if isinstance(v, MTree):
			yield from resolveCMDSpec(v)
		else:
			yield v

class SubprocessManager(Desk):
	def __init__(self, **kwargs):
		super().__init__(**kwargs)
		self.__semaphore = asyncio.Semaphore(max(1,multiprocessing.cpu_count()))

	@tool
	@asynccontextmanager
	async def startSubprocess(self, program : str | bytes | PathLike | CmdSpec, *args : str | bytes | PathLike, **kwargs):
		"""
		Returns an async context manager which, when entered starts the specified
		program with the given args as if by asyncio.create_subprocess_exec.

		This will block if starting the subprocess would exceed the process limit.

		Exiting the context manager sends a terminate to the process and waits for
		it to finish.
		"""
		pars : Iterable[str | bytes | PathLike]
		if isinstance(program, MTree):
			assert args == ()
			program,*pars = resolveCMDSpec(program)
		else:
			pars = args

		async with self.__semaphore:
			sp = await asyncio.create_subprocess_exec(program, *pars, **kwargs)
			try:
				yield sp
			finally:
				if sp.returncode is None:
					sp.terminate()
					await sp.wait()
