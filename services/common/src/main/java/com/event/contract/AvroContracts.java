package com.event.contract;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import org.apache.avro.Schema;
import org.apache.avro.generic.GenericDatumReader;
import org.apache.avro.generic.GenericDatumWriter;
import org.apache.avro.generic.GenericRecord;
import org.apache.avro.io.DecoderFactory;
import org.apache.avro.io.EncoderFactory;

/**
 * Loads the released Avro contracts and converts records.
 *
 * <p>Generic records are deliberate. The coordinator must look at an event exactly as its writer
 * produced it; a generated class would silently project every version onto one reader schema and hide
 * the drift this system is meant to detect.
 */
public final class AvroContracts {
    private static final Map<String, Schema> CACHE = new ConcurrentHashMap<>();

    private AvroContracts() {}

    /** @param name file name without extension, e.g. {@code task.review.v2} */
    public static Schema schema(String name) {
        return CACHE.computeIfAbsent(name, n -> {
            try (InputStream in = AvroContracts.class.getResourceAsStream("/avro/" + n + ".avsc")) {
                if (in == null) {
                    throw new IllegalArgumentException("Unknown contract " + n);
                }
                return new Schema.Parser().parse(in);
            } catch (IOException e) {
                throw new UncheckedIOException(e);
            }
        });
    }

    public static byte[] encode(GenericRecord record) {
        try {
            var out = new ByteArrayOutputStream();
            var encoder = EncoderFactory.get().binaryEncoder(out, null);
            new GenericDatumWriter<GenericRecord>(record.getSchema()).write(record, encoder);
            encoder.flush();
            return out.toByteArray();
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public static GenericRecord decode(Schema writer, byte[] payload) {
        try {
            return new GenericDatumReader<GenericRecord>(writer)
                    .read(null, DecoderFactory.get().binaryDecoder(payload, null));
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    /** Plain view of a record. Avro strings become {@link String}. */
    public static Map<String, Object> toMap(GenericRecord record) {
        var map = new LinkedHashMap<String, Object>();
        for (Schema.Field field : record.getSchema().getFields()) {
            Object value = plain(record.get(field.pos()));
            if (value != null) {
                map.put(field.name(), value);
            }
        }
        return map;
    }

    private static Object plain(Object value) {
        if (value instanceof CharSequence text) {
            return text.toString();
        }
        if (value instanceof List<?> list) {
            var copy = new ArrayList<Object>(list.size());
            list.forEach(item -> copy.add(plain(item)));
            return copy;
        }
        if (value instanceof Map<?, ?> source) {
            var copy = new HashMap<String, Object>();
            source.forEach((k, v) -> copy.put(k.toString(), plain(v)));
            return copy;
        }
        return value;
    }
}
