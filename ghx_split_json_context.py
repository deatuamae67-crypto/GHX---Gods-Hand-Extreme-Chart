"""Experimental lexical context predictor for lossless metadata coding.

Consumes original bytes, including whitespace and escapes. This is a v5
research primitive, not the Maximum v4 wire model or a JSON validator.
"""
class JsonContext:
    def __init__(self, *, max_depth=128):
        if not 1 <= max_depth <= 4096:
            raise ValueError("invalid depth budget")
        self.max_depth = max_depth
        self.stack = []
        self.in_string = False
        self.escaped = False
        self.previous = 0
        self.position = 0

    def context(self):
        return (len(self.stack), self.stack[-1] if self.stack else 0,
                int(self.in_string), int(self.escaped), self.previous)

    def update(self, byte):
        if not isinstance(byte, int) or not 0 <= byte <= 255:
            raise ValueError("invalid byte")
        if self.in_string:
            if self.escaped:
                self.escaped = False
            elif byte == 92:
                self.escaped = True
            elif byte == 34:
                self.in_string = False
        elif byte == 34:
            self.in_string = True
        elif byte in (123, 91):
            if len(self.stack) >= self.max_depth:
                raise ValueError("JSON depth budget exceeded")
            self.stack.append(byte)
        elif byte in (125, 93):
            expected = 123 if byte == 125 else 91
            if not self.stack or self.stack[-1] != expected:
                raise ValueError("unbalanced JSON structure")
            self.stack.pop()
        self.previous = byte
        self.position += 1

    def finish(self):
        if self.stack or self.in_string or self.escaped:
            raise ValueError("incomplete JSON structure")
