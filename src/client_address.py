######################################################################
#
#   Works out which address a visitor is connecting from
#
#   Used for the per-visitor limits on admin logins and notification
#   sockets. The bundled nginx connects from loopback and appends the
#   address it saw to X-Forwarded-For.
#
######################################################################
import ipaddress


def client_address(peer, forwarded_for, trusted_proxies=0):
    '''peer:             address of the direct connection
    forwarded_for:    list of X-Forwarded-For header values
    trusted_proxies:  number of proxies the hoster runs in front of nginx

    Entries are counted from the right, because a visitor can send any
    values they like and those end up on the left.'''
    if not is_loopback(peer):
        return group_address(peer)

    hops = [hop.strip() for value in forwarded_for for hop in value.split(',') if hop.strip()]
    if not hops:
        return group_address(peer)
    return group_address(hops[-min(trusted_proxies + 1, len(hops))])


def is_loopback(address):
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def is_public(address):
    '''False for private ranges, where one address may be a proxy or
    Docker gateway standing in for every visitor'''
    try:
        return ipaddress.ip_network(address, strict=False).is_global
    except ValueError:
        return False


def group_address(address):
    '''One IPv6 visitor usually has a whole /64 to pick addresses from'''
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return address
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return address
