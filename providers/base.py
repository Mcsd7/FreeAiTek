class Provider:
    name='base'
    def environment(self): raise NotImplementedError
    def validate(self,secret): raise NotImplementedError
