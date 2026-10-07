# app/persistence/checkpoint.py
# The agent's memory-on-disk. LangGraph's SqliteSaver writes each conversation's
# full state to a single file (seatall.db), keyed by thread_id (our session /
# group id). This REPLACES the in-memory GROUP_MEMORY dict: conversations now
# survive restarts and resume automatically — no manual history rebuilding.
#
# It's just a file you can open and inspect. Swapping to Postgres later is a
# one-line change (PostgresSaver), nothing else moves.

import os
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver

# Store the db next to the api app (apps/api/seatall.db).
_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "seatall.db")

# check_same_thread=False: FastAPI serves requests on a threadpool, and the same
# connection is reused across turns for the life of the process.
_conn = sqlite3.connect(_DB_PATH, check_same_thread=False)

checkpointer = SqliteSaver(_conn)
