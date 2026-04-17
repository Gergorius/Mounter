
from typing import *
from pathlib import Path
from ...mtree import *
from ...workspace import Desk, tool
from ...misc import once
from ...subprocess import CmdSpec

def __map(fun, iter : Iterable):
	return (fun(i) for i in iter)

class Compiler(Desk):
	@classmethod
	def init(cls) -> AsyncContextManager[Self]:
		if cls is not Compiler or cls.isEntered():
			return super().init()
		else:
			return GNULike.init() # type: ignore
	
	@tool
	def include(self, *directories : Path | str) -> CmdSpec:
		raise NotImplementedError()
	
	@tool
	def input(self, inputPath : Path | str) -> CmdSpec:
		raise NotImplementedError()
	
	@tool
	def output(self, outputPath : Path | str) -> CmdSpec:
		raise NotImplementedError()

class GNULike(Compiler):
	@classmethod
	def init(cls) -> AsyncContextManager[Self]:
		if cls is not GNULike or cls.isEntered():
			return super().init()
		else:
			return ClangCompiler.init() # type: ignore
	
	def _build(self, /, inputs : Group[Any,CmdSpec] = Group(), options : Group[Any,CmdSpec] = Group()) -> CmdSpec:
		raise NotImplementedError()
	
	def _options(self, category : Any, cs : Dict[Any,CmdSpec]) -> CmdSpec:
		return self._build(options = Group({category:Group(cs)}))
	
	@tool
	def include(self,*directories) -> CmdSpec:
		return self._options(__CAT_PRE,{("-I",k) : Const("-I",k) for k in __map(Path,directories)})

	# If we are not running stages, the args corresponding to those stages must be empty.
	# Limiting to one input when not linking is up for debate.
	
	@tool
	@once
	def preprocess(self) -> CmdSpec:
		return self._build(options=Group({"stage":Const("-E"), __CAT_COMP:Const(),__CAT_ASS:Const(),__CAT_LINK:Const()}))
	
	@tool
	@once
	def compile(self) -> CmdSpec:
		return self._build(options=Group({"stage":Const("-S"), __CAT_ASS:Const(),__CAT_LINK:Const()}))

	@tool
	@once
	def assemble(self) -> CmdSpec:
		return self._build(options=Group({"stage":Const("-c"), __CAT_LINK:Const()}))
	
	@tool
	@once
	def check(self) -> CmdSpec:
		return self._build(options=Group({"stage":Const("-fsyntax-only"), __CAT_ASS:Const(),__CAT_LINK:Const()}))

	@tool
	def input(self, *inputs) -> CmdSpec:
		return self._build(inputs=Group({k : Const(Path(k)) for k in inputs}))
	
	@tool
	def output(self, outputPath) -> CmdSpec:
		return self._options(__CAT_GENERAL, {"-o" : Const("-o", Path(outputPath))})
	
	@tool
	def enableWarnings(self, *warnings) -> CmdSpec:
		return self._options(__CAT_GENERAL, {("-W",x) : Const(f"-W{x}") for x in __map(str,warnings)})
	
	@tool
	def disableWarnings(self, *warnings) -> CmdSpec:
		return self._options(__CAT_GENERAL, {("-W",x) : Const(f"-Wno-{x}") for x in __map(str,warnings)})
	
	@tool
	def std(self, version : int = -2, gnu : bool = False) -> CmdSpec:
		return self._options(__CAT_GENERAL, {"-std" : _GnuSTDOption(version,gnu)})

class ClangCompiler(GNULike):

	def _build(self,/, inputs : Group[Any,CmdSpec] = Group(), options : Group[Any,CmdSpec] = Group()) -> CmdSpec:
		return Vector((Const("clang++"), options, Const("--"), inputs))

	@tool
	def emitLLVM(self) -> CmdSpec:
		# Note: This flag also affects the compilation stage.
		return self._options(__CAT_ASS, {"-emit-llvm" : Const("-emit-llvm")})
	

__CAT_GENERAL = None
__CAT_PRE  = "pre"
__CAT_COMP = "com"
__CAT_ASS  = "ass"
__CAT_LINK = "link"

class _GnuSTDOption(MTree[str]):
	__version : int
	__gnu : bool
	__strVal : str | None = None
	def __new__(cls, v : int, gnu : bool):
		self = super().__new__(cls)
		self.__version = v
		self.__gnu = gnu
		return self
	
	@property
	def idempotent(self): return True
	
	def __iter__(self):
		if self.__strVal is None:
			b = "gnu" if self.__gnu else "c"
			vn = 100 + self.__version if self.__version < 0 else self.__version
			self.__strVal = f"-std={b}++{vn}"
		yield self.__strVal
	
	def __add__(l, r):
		if not isinstance(r,_GnuSTDOption): return NotImplemented
		if l is r: return l
		return _GnuSTDOption(max(l.__version,r.__version),(l.__gnu or r.__gnu))
	
	def __hash__(self):
		return hash((self.__version,self.__gnu))
	
	def __eq__(l, r):
		return l is r or type(l) == type(r) and l.__version == r.__version and l.__gnu == r.__gnu
