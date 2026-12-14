#ifndef UDP_H
#define UDP_H

#include <netinet/in.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define UDP_DATA 1200
#define UDP_RETRY 100

// Номер 0 используется только для подтверждения
typedef struct {
    uint32_t session;
    uint32_t number;
    uint32_t ack;
    char data[UDP_DATA];
} UdpPacket;

typedef struct {
    struct sockaddr_in address;
    uint32_t session; // номер запуска клиента
    uint32_t received; // последний принятый пакет
    uint32_t sent; // последний отправленный пакет
    UdpPacket packet; // копия до получения подтверждения
    size_t size;
    long long retry_at;
} UdpPeer;

int UdpRead(int fd, UdpPacket *packet, struct sockaddr_in *address);
bool UdpAccept(int fd, UdpPeer *peer, const UdpPacket *packet);
int UdpSend(int fd, UdpPeer *peer, const char *text, size_t size);
void UdpRetry(int fd, UdpPeer *peer);

#endif
