"""Genie, the chat agent. One message goes through these files in this order:

routes   checks who is asking and opens the event stream
store    saves the message and loads the chat, the cart and the rules, in one transaction
agent    the loop: ask the model, run its tool calls, repeat
prompt   what the model is told
llm      the HTTP client for the model
tools    which tools and arguments the model may use, and what it sees of the results
mcp_client  runs a tool on our own /mcp
confirm  previews, the user's yes, and place_order, with no model involved
stream   collects the events for the browser
"""
