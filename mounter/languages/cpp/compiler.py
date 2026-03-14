
from typing import *
from pathlib import Path
from ...cmdspec import *
from ...workspace import Desk, tool
from ...misc import once

class Compiler(Desk):
	@classmethod
	def init(cls):
		if cls is not Compiler or cls.isEntered():
			return super().init()
		else:
			return ClangCompiler.init()
	
	@tool
	def include(self, *directories : Path | str) -> CmdSpec:
		raise NotImplementedError()
	
	@tool
	def input(self, inputPath : Path | str) -> CmdSpec:
		raise NotImplementedError()
	
	@tool
	def output(self, outputPath : Path | str) -> CmdSpec:
		raise NotImplementedError()

def __strs(iter : Iterable):
	for i in iter: yield str(i)

__CAT_GENERAL = None
__CAT_PRE  = "pre"
__CAT_COMP = "com"
__CAT_ASS  = "ass"
__CAT_LINK = "link"

class ClangCompiler(Compiler):

	def _build(self,/, inputs = Group(), options = Group()):
		return Struct(Unit("clang++"), inputs, options)

	def _options(self, category : Any, cs : Dict[Any,CmdSpec]):
		return self._build(options=Group({category:Group(cs)}))
	
	@tool
	def include(self,*directories) -> CmdSpec:
		return self._options(__CAT_PRE,{("-I",k) : units("-I",k) for k in __strs(directories)})

	# If we are not running stages, the args corresponding to those stages must be empty.
	
	@tool
	@once
	def preprocess(self) -> CmdSpec:
		e = CmdSpec.EMPTY
		return self._build({"stage":Unit("-E"), __CAT_COMP:e,__CAT_ASS:e,__CAT_LINK:e})
	
	@tool
	@once
	def compile(self) -> CmdSpec:
		e = CmdSpec.EMPTY
		return self._build({"stage":Unit("-S"), __CAT_ASS:e,__CAT_LINK:e})

	@tool
	@once
	def assemble(self) -> CmdSpec:
		e = CmdSpec.EMPTY
		return self._build({"stage":Unit("-c"), __CAT_LINK:e})

	@tool
	def input(self, *inputs) -> CmdSpec:
		return self._build(inputs=Group({k : Unit(k) for k in __strs(inputs)}))
	
	@tool
	def output(self, outputPath) -> CmdSpec:
		return self._options(__CAT_GENERAL, {"-o" : units("-o", str(outputPath))})
	
	@tool
	def enableWarnings(self, *warnings) -> CmdSpec:
		return self._options(__CAT_GENERAL, {("-W",x) : Unit(f"-W{x}") for x in __strs(warnings)})
	
	@tool
	def disableWarnings(self, *warnings) -> CmdSpec:
		return self._options(__CAT_GENERAL, {("-W",x) : Unit(f"-Wno-{x}") for x in __strs(warnings)})
