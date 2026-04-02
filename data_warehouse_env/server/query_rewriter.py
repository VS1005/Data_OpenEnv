import sqlglot
from sqlglot import exp

class QueryRewriter:
    def __init__(self):
        pass

    def rewrite_query(self, query_sql: str, derived_objects: list) -> str:
        """
        Dynamically route a genuine SQL query intercept utilizing sqlglot.
        Replaces references to base tables with materialized views dynamically
        if the agent has created equivalent tables under the `derived` namespace.
        """
        try:
            parsed = sqlglot.parse_one(query_sql)
            
            for dobj in derived_objects:
                if dobj["object_type"] != "table":
                    continue
                dt_name = dobj["name"]
                if "." not in dt_name:
                    continue
                    
                schema, tb_name = dt_name.split(".")
                # Assume generic substitution: base queries targeting 'tb_name'
                # get routed to 'schema.tb_name'
                
                # Transform function for AST
                def swap_table(node):
                    if isinstance(node, exp.Table) and node.name.lower() == tb_name.lower():
                        return sqlglot.parse_one(dt_name).find(exp.Table)
                    return node
                    
                parsed = parsed.transform(swap_table)
                
            return parsed.sql()
                
        except Exception as e:
            # Fallback to original query if parse fails
            return query_sql

