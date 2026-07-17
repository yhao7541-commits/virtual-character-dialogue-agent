def test_langchain_langgraph_stack_is_available() -> None:
    import langchain
    import langgraph
    from langchain_core.messages import AIMessage, HumanMessage
    from langchain_core.tools import tool
    from langgraph.graph import StateGraph

    assert langchain is not None
    assert langgraph is not None
    assert HumanMessage(content="hello").content == "hello"
    assert AIMessage(content="hi").content == "hi"
    assert callable(tool)
    assert StateGraph is not None

