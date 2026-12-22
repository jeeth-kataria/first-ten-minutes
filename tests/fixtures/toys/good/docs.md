# Greeter Quickstart

Install greeter and run it:

```bash
echo '{"name": "world"}' > /work/input.json
python3 -c "import json; d=json.load(open('/work/input.json')); open('/work/out.txt','w').write(f'hello {d[\"name\"]}')"
```

Your output file will contain a greeting.
