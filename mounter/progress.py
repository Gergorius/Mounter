
from contextvars import ContextVar
from typing import ContextManager, List
from enum import Enum
from contextlib import asynccontextmanager
import itertools
import shutil
import asyncio

from .exceptions import MounterException
from .workspace import Desk

class ProgressUnitState(Enum):
	PENDING = 0
	"""
	ProgressUnit was just initialized and the corresponding task is waiting on dependencies.
	Pending means we only know that a task _exists_ and it should take up space on the
	progress bar.
	"""
	RUNNING = 1
	"""
	ProgressUnit was set as running.
	"""
	SKIPPED = 2
	"""
	ProgressUnit was exited with an exception without being set as running.
	(Likely due to an error emitted by a dependency or cancellation.)
	"""
	UP_TO_DATE = 3
	"""
	ProgressUnit was set as up to date.
	"""
	DONE = 4
	"""
	ProgressUnit was exited normally after being set as running.
	"""
	FAILED = 5
	"""
	ProgressUnit was exited with an exception after being set as running.
	"""
	STOPPED = 6
	"""
	ProgressUnit was exited with an asyncio CancelledError after being set as running.
	"""

class ProgressMode(Enum):
	NO_DISPLAY = 0
	"""
	Display absolutely nothing.
	"""
	ERRORS_ONLY = 1
	"""
	Display errors only.
	"""
	SHORT_DISPLAY = 2
	"""
	Display a progress bar and errors.
	"""
	VERBOSE_DISPLAY = 3
	"""
	Display everything.
	"""

_NAME_SET = -1

def _divideUp(tickCount,maxTicks):
	maxTicks = min(tickCount,maxTicks)
	if maxTicks == 0:
		yield 0
		return
	for i in range(maxTicks + 1):
		yield (i * tickCount) // maxTicks

class ProgressUnit():
	def __init__(self, changeListener) -> None:
		super().__init__()
		self.__state : ProgressUnitState = ProgressUnitState.PENDING
		self.__r = changeListener
		self.__name = None
		self._pid = None
	
	def setName(self, name : str):
		self.__name = name
		self.__r(self,_NAME_SET)
	
	def getName(self):
		return self.__name
	
	def _setState(self, state : ProgressUnitState):
		self.__state = state
		self.__r(self,state)
	
	def setRunning(self):
		self._setState(ProgressUnitState.RUNNING)
	
	def setUpToDate(self):
		self._setState(ProgressUnitState.UP_TO_DATE)
	
	def getSortKey(self):
		if self.__state == ProgressUnitState.PENDING:
			return 10
		return 0

	def getState(self):
		return self.__state
	
	def __enter__(self):
		return self
	
	def __exit__(self, exc_type, exc_value, traceback):
		if exc_type is None:
			assert self.__state != ProgressUnitState.PENDING,(
				"ProgressUnit must be marked as either running or up-to-date before exiting normally.")
			if self.__state is ProgressUnitState.RUNNING:
				self._setState(ProgressUnitState.DONE)
		elif self.__state is ProgressUnitState.PENDING:
			self._setState(ProgressUnitState.SKIPPED)
		else:
			if issubclass(exc_type, asyncio.CancelledError):
				self._setState(ProgressUnitState.STOPPED)
			else:
				self._setState(ProgressUnitState.FAILED)

PROGRESS_MODE = ContextVar(default=ProgressMode.SHORT_DISPLAY)

class Progress:
	def __init__(self, context) -> None:
		super().__init__(context)
		self.__sequence : List[ProgressUnit] = []
		self.__displayMode = PROGRESS_MODE.get()
		self.__counter = 0
	
	def register(self):
		unit = ProgressUnit(self.__onUnitChange)
		self.__sequence.append(unit)
		self.__printNonVerbose()
		return unit
	
	def __count(self, type):
		return sum(x.getState() == type for x in self.__sequence)
	
	def __generateProgressBarString(self):
		self.__sequence.sort(key = ProgressUnit.getSortKey)
		numLen = len(str(len(self.__sequence)))
		(termWidth,_) = shutil.get_terminal_size()

		dmax = min(termWidth,80) - 5 - numLen*2

		istr = []

		for (a,b) in itertools.pairwise(_divideUp(max, dmax)):
			subList = [p.getState() for p in self.__sequence[a:b]]
			if ProgressUnitState.RUNNING in subList:
				istr.append(">")
			elif ProgressUnitState.STOPPED in subList:
				istr.append("/")
			elif ProgressUnitState.PENDING in subList:
				istr.append(" ")
			elif ProgressUnitState.FAILED in subList:
				istr.append("!")
			elif ProgressUnitState.SKIPPED in subList:
				istr.append(".")
			elif ProgressUnitState.UP_TO_DATE in subList:
				istr.append("=")
			else:
				istr.append("-")
		
		return f"[{"".join(istr)}]"
	
	def __generateProgressSlashString(self):
		self.__sequence.sort(key = ProgressUnit.getSortKey)
		max = len(self.__sequence)
		maxs = str(max)
		numLen = len(maxs)
		
		doneCount = self.__count(ProgressUnitState.DONE)
		skipCount = self.__count(ProgressUnitState.SKIPPED)
		failCount = self.__count(ProgressUnitState.FAILED)
		utdCount = self.__count(ProgressUnitState.UP_TO_DATE)

		value = doneCount + skipCount + failCount + utdCount

		return f"{value:{numLen}}/{maxs}"
	
	def __printNonVerbose(self):
		bar = self.__generateProgressBarString()
		per = self.__generateProgressSlashString()
		print(f" {bar} {per}",end='\r')

	def __onUnitChange(self, unit : ProgressUnit, changeType):
		if unit._pid is None:
			self.__counter += 1
			unit._pid = self.__counter
		if changeType == _NAME_SET:
			return
		if self.__displayMode == ProgressMode.NO_DISPLAY:
			return
		if changeType != ProgressUnitState.FAILED:
			if self.__displayMode == ProgressMode.SHORT_DISPLAY:
				self.__printNonVerbose()
			return
		per = self.__generateProgressSlashString()
		unitName = unit.getName()
		if changeType == ProgressUnitState.RUNNING:
			detail = f"[{unit._pid}] Started: {unitName}"
		elif changeType == ProgressUnitState.DONE:
			detail = f"[{unit._pid}] Done."
		elif changeType == ProgressUnitState.FAILED:
			detail = f"[{unit._pid}] Failed: {unitName}"
		elif changeType == ProgressUnitState.SKIPPED:
			detail = f"[{unit._pid}] Skipped."
		elif changeType == ProgressUnitState.UP_TO_DATE:
			detail = f"[{unit._pid}] Up to date."
		else:
			return
		print(f" {per} {detail}")
		if self.__displayMode == ProgressMode.SHORT_DISPLAY:
			bar = self.__generateProgressBarString()
			print(f" {bar} {per}",end='\r') # Always show progress bar even if an error happens.
	
	def printFinalStatistics(self):
		nameList = [
			(ProgressUnitState.PENDING,"pending"),
			(ProgressUnitState.RUNNING,"running"),
			(ProgressUnitState.DONE,"succeeded"),
			(ProgressUnitState.UP_TO_DATE,"up to date"),
			(ProgressUnitState.FAILED,"failed"),
			(ProgressUnitState.SKIPPED,"skipped"),
			(ProgressUnitState.STOPPED,"stopped")
		]
		reports = []
		for (t,n) in nameList:
			count = self.__count(t)
			if count != 0:
				if count == len(self.__sequence):
					count = "All"
				reports.append(f"{count} {n}")
		print(f", ".join(reports) + ".")

@Desk
@asynccontextmanager
async def _progress():
	p = Progress()
	try:
		yield p
	finally:
		p.printFinalStatistics()

async def initProgress():
	await _progress.setup()

def createProgressUnit():
	return _progress.get().register()