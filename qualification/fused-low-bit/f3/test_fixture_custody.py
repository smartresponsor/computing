#!/usr/bin/env python3
import hashlib
import os
from pathlib import Path
import tempfile
from verify_fixtures import read_fixed

def main():
    data=b"exact adapter fixture"
    expected={"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()}
    with tempfile.TemporaryDirectory() as d:
        base=Path(d);p=base/"file";p.write_bytes(data);p.chmod(0o400)
        assert read_fixed(p,len(data),expected)==data
        def rejected(fn):
            try:fn()
            except (ValueError,OSError):return
            raise AssertionError("invalid accepted")
        link=base/"symlink";link.symlink_to(p)
        rejected(lambda:read_fixed(link,len(data),expected))
        hard=base/"hardlink";os.link(p,hard)
        rejected(lambda:read_fixed(p,len(data),expected));hard.unlink()
        p.chmod(0o666);rejected(lambda:read_fixed(p,len(data),expected))
        p.chmod(0o600);p.write_bytes(b"x"*len(data));p.chmod(0o400)
        rejected(lambda:read_fixed(p,len(data),expected))
        rejected(lambda:read_fixed(p,len(data)-1))
        p.chmod(0o600);p.write_bytes(b"");p.chmod(0o400)
        rejected(lambda:read_fixed(p,len(data)))
        rejected(lambda:read_fixed(base,len(data)))
    print("F3_OFFLINE_CUSTODY_NEGATIVE_PASS 7; NOT_RUNTIME_ADMISSION")
if __name__=="__main__":main()
