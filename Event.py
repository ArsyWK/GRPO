from dataclasses import dataclass
from typing import Literal, Optional

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

from Building_Type import Building, Shell, BUILDING_CLASSES

class Event_reward:
    pass


class Event:
    def __init__(self,message:str,choices:bool,reward:Event_reward):
        pass
    pass