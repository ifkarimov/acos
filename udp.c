#include "udp.h"
#include "network.h"

#include <arpa/inet.h>
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>

#define HEADER_SIZE offsetof(UdpPacket, data)

// Каждая сторона ждёт подтверждения только своего пакета
static uint32_t next_number(uint32_t number) {
    return number == UINT32_MAX ? 1 : number + 1;
}

static void send_packet(int fd, UdpPeer *peer, UdpPacket *packet, size_t size) {
    packet->session = htonl(peer->session);
    packet->ack = htonl(peer->received);
    ssize_t sent;
    // У клиента адрес сервера уже задан в connect
    if (peer->address.sin_family == AF_INET) {
        sent = sendto(fd, packet, HEADER_SIZE + size, 0, (struct sockaddr *)&peer->address, sizeof(peer->address));
    } else {
        sent = send(fd, packet, HEADER_SIZE + size, 0);
    }
    if (sent == -1 && errno != EINTR && errno != EAGAIN && errno != EWOULDBLOCK) {
        perror("UDP send");
    }
}

void UdpRetry(int fd, UdpPeer *peer) {
    long long now = NetworkTime();
    if (peer->size != 0 && now >= peer->retry_at) {
        send_packet(fd, peer, &peer->packet, peer->size);
        peer->retry_at = now + UDP_RETRY;
    }
}

int UdpSend(int fd, UdpPeer *peer, const char *text, size_t size) {
    if (peer->size != 0 || size == 0 || size > UDP_DATA) {
        return -1;
    }
    peer->sent = next_number(peer->sent);
    peer->packet.number = htonl(peer->sent);
    memcpy(peer->packet.data, text, size);
    peer->size = size;
    peer->retry_at = 0;
    UdpRetry(fd, peer);
    return 0;
}

// На Linux MSG_TRUNC возвращает полную длину датаграммы, даже если буфера не хватило
int UdpRead(int fd, UdpPacket *packet, struct sockaddr_in *address) {
    socklen_t length = sizeof(*address);
    ssize_t size = recvfrom(fd, packet, HEADER_SIZE + UDP_DATA, MSG_TRUNC, (struct sockaddr *)address, &length);
    if (size == -1) {
        return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR ? 0 : -1;
    }
    if ((size_t)size < HEADER_SIZE || (size_t)size > HEADER_SIZE + UDP_DATA) {
        return 0;
    }
    packet->session = ntohl(packet->session);
    packet->number = ntohl(packet->number);
    packet->ack = ntohl(packet->ack);
    if (packet->session == 0 || (packet->number == 0) != ((size_t)size == HEADER_SIZE)) {
        return 0;
    }
    return (int)size;
}

bool UdpAccept(int fd, UdpPeer *peer, const UdpPacket *packet) {
    if (packet->session != peer->session) {
        return false;
    }
    if (packet->ack == peer->sent) {
        peer->size = 0;
    }
    if (packet->number == 0) {
        return false;
    }
    // Если пропало подтверждение, отправляем его ещё раз, но действие не повторяем
    bool accepted = packet->number == next_number(peer->received);
    if (accepted) {
        peer->received = packet->number;
    }
    UdpPacket reply = {0};
    send_packet(fd, peer, &reply, 0);
    return accepted;
}
