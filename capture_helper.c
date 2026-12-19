/*
 * rob-capture: grabs screen regions through the KWin ScreenShot2 D-Bus API.
 *
 * Reads "x y width height" lines on stdin and writes the raw pixels of each
 * region to stdout, prefixed by a 24 byte header:
 *
 *   magic "RBS1" | width | height | stride | format   (uint32 little endian)
 *
 * The pixels are the QImage format reported by KWin, BGRA for format 4 and
 * RGBA for format 6.
 */

#include <gio/gio.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define SERVICE "org.kde.KWin.ScreenShot2"
#define OBJECT_PATH "/org/kde/KWin/ScreenShot2"
#define INTERFACE "org.kde.KWin.ScreenShot2"

static uint32_t read_u32(GVariant *result, const char *key, uint32_t fallback)
{
    GVariant *value = g_variant_lookup_value(result, key, NULL);
    if (!value) {
        return fallback;
    }
    const GVariantType *type = g_variant_get_type(value);
    uint32_t number;
    if (g_variant_type_equal(type, G_VARIANT_TYPE_UINT32)) {
        number = g_variant_get_uint32(value);
    } else if (g_variant_type_equal(type, G_VARIANT_TYPE_INT32)) {
        number = (uint32_t)g_variant_get_int32(value);
    } else if (g_variant_type_equal(type, G_VARIANT_TYPE_INT64)) {
        number = (uint32_t)g_variant_get_int64(value);
    } else {
        number = fallback;
    }
    g_variant_unref(value);
    return number;
}

static uint8_t *read_all(int fd, size_t *size)
{
    size_t capacity = 1 << 16;
    size_t total = 0;
    uint8_t *buffer = malloc(capacity);
    if (!buffer) {
        return NULL;
    }
    while (1) {
        if (total == capacity) {
            capacity *= 2;
            uint8_t *grown = realloc(buffer, capacity);
            if (!grown) {
                free(buffer);
                return NULL;
            }
            buffer = grown;
        }
        ssize_t got = read(fd, buffer + total, capacity - total);
        if (got <= 0) {
            break;
        }
        total += (size_t)got;
    }
    *size = total;
    return buffer;
}

int main(void)
{
    GError *error = NULL;
    GDBusConnection *bus = g_bus_get_sync(G_BUS_TYPE_SESSION, NULL, &error);
    if (!bus) {
        fprintf(stderr, "rob-capture: no session bus: %s\n", error->message);
        return 1;
    }

    char line[128];
    while (fgets(line, sizeof(line), stdin)) {
        int x, y, width, height;
        if (sscanf(line, "%d %d %d %d", &x, &y, &width, &height) != 4) {
            continue;
        }

        int fds[2];
        if (pipe(fds) != 0) {
            fprintf(stderr, "rob-capture: pipe failed\n");
            return 1;
        }
        GUnixFDList *fd_list = g_unix_fd_list_new();
        g_unix_fd_list_append(fd_list, fds[1], NULL);

        GVariantBuilder builder;
        g_variant_builder_init(&builder, G_VARIANT_TYPE("a{sv}"));
        GVariant *params = g_variant_new("(iiuua{sv}h)", x, y, (guint)width, (guint)height, &builder, 0);
        GVariant *reply = g_dbus_connection_call_with_unix_fd_list_sync(
            bus, SERVICE, OBJECT_PATH, INTERFACE, "CaptureArea", params, NULL,
            G_DBUS_CALL_FLAGS_NONE, 5000, fd_list, NULL, NULL, &error);
        close(fds[1]);
        g_object_unref(fd_list);

        if (!reply) {
            fprintf(stderr, "rob-capture: %s\n", error->message);
            g_clear_error(&error);
            close(fds[0]);
            uint8_t failed[24];
            memset(failed, 0, sizeof(failed));
            memcpy(failed, "RBER", 4);
            fwrite(failed, 1, sizeof(failed), stdout);
            fflush(stdout);
            continue;
        }

        size_t size = 0;
        uint8_t *pixels = read_all(fds[0], &size);
        close(fds[0]);

        GVariant *result = g_variant_get_child_value(reply, 0);
        uint32_t image_width = read_u32(result, "width", (uint32_t)width);
        uint32_t image_height = read_u32(result, "height", (uint32_t)height);
        uint32_t stride = read_u32(result, "stride", image_width * 4);
        uint32_t format = read_u32(result, "format", 4);

        uint8_t header[24];
        memcpy(header, "RBS1", 4);
        uint32_t values[5] = {image_width, image_height, stride, format, (uint32_t)size};
        for (int index = 0; index < 5; index++) {
            header[4 + index * 4] = (uint8_t)(values[index] & 0xff);
            header[5 + index * 4] = (uint8_t)((values[index] >> 8) & 0xff);
            header[6 + index * 4] = (uint8_t)((values[index] >> 16) & 0xff);
            header[7 + index * 4] = (uint8_t)((values[index] >> 24) & 0xff);
        }
        fwrite(header, 1, sizeof(header), stdout);
        if (pixels) {
            fwrite(pixels, 1, size, stdout);
            free(pixels);
        }
        fflush(stdout);

        g_variant_unref(result);
        g_variant_unref(reply);
    }
    return 0;
}
