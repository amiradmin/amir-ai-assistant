from assistant.timescale_store import connection,init_schema
if __name__=="__main__":
    with connection() as conn:
        init_schema(conn)
