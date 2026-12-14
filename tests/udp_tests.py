import re
import socket
import struct
import time


header = struct.Struct('!III')


def datagrams(Session):
    with Session() as session, socket.socket(type=socket.SOCK_DGRAM) as client:
        client.connect(('127.0.0.1', int(session.port)))
        client.settimeout(1)

        def reply(number, marker):
            while True:
                data = client.recv(2048)
                token, seq, ack = header.unpack_from(data)
                if seq:
                    client.send(header.pack(token, 0, seq))
                if token == number and marker in data[header.size:]:
                    return data

        # Слишком большой пакет нельзя принять за корректный по его началу
        client.send(b'')
        client.send(header.pack(1, 1, 0) + b'HELLO 1 pump 0'.ljust(1199) + b'\nextra')
        for number, text in enumerate([b'HELLO 1 sensor 2\n', b'HELLO 2 observer 0\n', b'HELLO 1 pump 0\x00\n',
                                       b'HELLO 1 pump 0\nSTEP\n', b'HELLO 1 pump 0'], 2):
            client.send(header.pack(number, 1, 0) + text)
            reply(number, b'@error ')

        hello = header.pack(10, 1, 0) + b'HELLO 1 pump 0\n'
        client.send(hello)
        client.send(hello)
        reply(10, b'@ready ')
        client.send(header.pack(10, 3, 1) + b'QUIT\n')
        client.send(header.pack(10, 2, 1) + b'PING\n')
        reply(10, b'@pong')
        client.send(header.pack(10, 3, 2) + b'QUIT\n')
        assert 'pump 0: absent' in session.admin('list')
        client.send(hello)
        assert 'pump 0: absent' in session.admin('list')
        session.worker('pump', 0)
        other = session.launch('water_server', '1', '20', '42')
        session.expected[other] = 2
        assert other.wait(timeout=3) == 2
        session.admin('stop')
        session.finish()
    print('UDP: malformed packets, duplicate registration, out-of-order commands and occupied port passed', flush=True)


def losses(Session, roles):
    # Между датчиком и сервером ставим ещё один сокет, чтобы терять и дублировать пакеты
    with Session(ticks=25, delay=50) as session, socket.socket(type=socket.SOCK_DGRAM) as relay:
        observer = session.observer()
        for role, count in roles:
            for index in range(count):
                if (role, index) != ('sensor', 0):
                    session.worker(role, index)
        relay.bind(('127.0.0.1', 0))
        relay.settimeout(0.1)
        server = ('127.0.0.1', int(session.port))
        session.port = str(relay.getsockname()[1])
        sensor = session.launch('water_client', 'sensor', '0')
        session.port = str(server[1])
        dropped = set()
        steps = {}
        client = None
        deadline = time.monotonic() + 6
        while session.server.poll() is None:
            assert time.monotonic() < deadline
            try:
                data, source = relay.recvfrom(2048)
            except socket.timeout:
                continue
            if source != server:
                client = source
            target = client if source == server else server
            body = data[header.size:]
            marker = next((part for part in [b'HELLO', b'@ready', b'STEP\n', b'@step', b'@done'] if part in body), None)
            if marker and marker not in dropped:
                dropped.add(marker)
                continue
            if body == b'STEP\n':
                # После четырёх шагов вместо нового запроса отправляем старый
                if len(steps) == 4:
                    data = next(iter(steps.values()))
                steps[header.unpack_from(data)[1]] = data
            relay.sendto(data, target)
            if body:
                relay.sendto(data, target)

        session.finish()
        assert len(dropped) == 5
        text = session.text(sensor)
        assert text.count('[REGISTER]') == text.count('[FINISH]') == 1
        ids = re.findall(r'\[SENSOR\].*North Reservoir.*message #(\d+)', text)
        assert len(ids) == len(set(ids)) == len(steps) == 4, (ids, steps, text)
        assert ids == re.findall(r'\[SENSOR\].*North Reservoir.*message #(\d+)', session.text(observer))
    print('UDP: lost registration, step, response and final packet, duplicated traffic passed', flush=True)


def slow_reader(Session):
    with Session(delay=5) as session, socket.socket(type=socket.SOCK_DGRAM) as client:
        client.sendto(header.pack(1, 1, 0) + b'HELLO 1 observer 0\n', ('127.0.0.1', int(session.port)))
        session.wait(session.server, '[CONNECT] observer')
        observer = session.observer()
        session.participants()
        session.wait(session.server, 'cannot receive output fast enough')
        session.admin('stop')
        session.finish()
        assert 'SUMMARY' in session.text(observer)
    print('UDP: an observer without acknowledgements cannot block the server', flush=True)
